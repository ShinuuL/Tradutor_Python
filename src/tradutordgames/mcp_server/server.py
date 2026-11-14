"""Servidor MCP stdio do TradutorDGames (ETAPA 3 — apply/restore gated).

ETAPA 1: scaffold com ``ping`` e ``mcp_status``.
ETAPA 2: quatro tools de LEITURA que embrulham (via import) funcoes
existentes do pipeline — nao copiam logica:
  - ``scan_game``       -> scanner.iter_files/scan_file (``tradutordgames.scanner``)
  - ``tm_lookup``       -> TMStore / ChainedTM + SQLite do host em modo
                           somente leitura (SELECT por hash espelha o
                           contrato de ``TranslationDB.lookup``; a classe
                           nao e usada porque abrir o arquivo exige
                           permissao de escrita — ver ``_ReadonlyDbTM``)
  - ``preview_pending`` -> pipeline.classify_lowcost (sem LLM)
  - ``validate_pair``   -> placeholders.validate_pair + validadores base

ETAPA 3: escrita APENAS com gate explicito + resources + prompt.
  - ``apply_files(translated_dir, game_root, i_approve_write_game_files)``
    embrulha ``cmd_apply`` (e referencia ``apply_to_copy`` do appliers):
    por padrao e DRY-RUN — sem a flag a tool RECUSA (espelha o exit 3) e
    nada e escrito; com a flag gera backup ``.bak`` byte-identico e
    ``applied_manifest.json`` antes de qualquer escrita. Trava de raiz:
    ``game_root`` nunca pode ser a raiz do projeto e ``translated_dir`` nao
    pode ser igual, estar dentro de ``game_root`` nem conter ``game_root``;
    copias independentes em ``tests/`` seguem permitidas.
  - ``restore(manifest, i_approve_write_game_files)`` embrulha ``cmd_restore``
    (sha256 dos backups conferido contra ``sha256_before`` antes da primeira
    escrita); sem a flag, recusa e nada e gravado.

  - Resources de LEITURA dos artefatos ja gerados:
    ``scan://<jogo>/report`` (scan.jsonl), ``tm://global`` e ``tm://<jogo>``
    (JSONL da memoria de traducao).
  - Prompt ``translate_chunk``: SYSTEM_PROMPT atual do motor + regra
    anti-colchetes e preservacao de {}, %s, tags — sem chamar LLM.

Regras gerais:
  - Nenhuma tool chama LLM: TM e classificacao low-cost sao offline.
  - Todo ``game_id``/parametro de URI e SANITIZADO antes de virar caminho
    (``re.sub(r"[^A-Za-z0-9._-]+","_", ...)`` + rejeicao de ``..`` e
    absolutos) — PRÉ-REQUISITO desta etapa.
  - O SQLite do host e aberto em modo somente leitura (URI
    ``file:...?mode=ro&immutable=1``): nenhum arquivo e criado ou
    modificado (sem ``-wal``/``-shm``, sem seed, sem DDL).
  - Saidas auditaveis do scan vao somente para ``reports/`` dentro da raiz
    do projeto; apply/restore escrevem no jogo SOMENTE com a flag.
Transporte padrao: stdio (``main()`` -> ``mcp.run()``).
"""

from __future__ import annotations

import contextlib
import csv
import io
import json
import re
import sqlite3
from importlib.metadata import PackageNotFoundError, version as _package_version
from pathlib import Path
from urllib.parse import quote

from tradutordgames import __version__ as _TDG_VERSION
from tradutordgames.mcp_server.emulator import register_tools as _register_emu_tools

try:
    from mcp.server import MCPServer  # MCP SDK v2
    MCP_SDK_V2 = True
except ImportError:  # pragma: no cover - fallback para o SDK v1
    from mcp.server.fastmcp import FastMCP as MCPServer  # type: ignore[no-redef]
    MCP_SDK_V2 = False

try:
    from mcp.server.mcpserver.tools.tool_manager import ToolError as _MCPToolError
except ImportError:  # pragma: no cover - caminho interno pode mudar entre SDKs
    _MCPToolError = ValueError

try:
    MCP_PACKAGE_VERSION = _package_version("mcp")
except PackageNotFoundError:  # pragma: no cover
    MCP_PACKAGE_VERSION = "unknown"

PROJECT_NAME = "TradutorDGames"
SERVER_VERSION = _TDG_VERSION

# Raiz do projeto: src/tradutordgames/mcp_server/server.py -> raiz do repo.
#
# ESTA DERIVACAO E CRITICA: ``PROJECT_ROOT`` ancora a trava "game_root nunca pode
# ser a raiz do projeto" e a saida de scan/TM (``reports/``). Os 4 niveis
# assumem o layout src/ do pacote instalavel (src/tradutordgames/mcp_server/).
# Um ``pip install`` NAO-EDITAVEL quebraria a derivacao (o arquivo passaria a
# morar em site-packages/tradutordgames/mcp_server/, parents[3] =
# site-packages) — por isso o Dockerfile instala com ``pip install -e .``.
PROJECT_ROOT = Path(__file__).resolve().parents[3]

# O nucleo do pipeline e importado pelo namespace do PACOTE (``tradutordgames.*``)
# — nada de sys.path. Vale tanto para o repo clonado (pythonpath=src do pytest /
# pip install -e .) quanto para qualquer outro contexto de import.
try:
    from tradutordgames import scanner as _ext
    from tradutordgames.global_tm import ChainedTM
    from tradutordgames.placeholders import validate_pair as _validate_pair
    from tradutordgames.prompt import SYSTEM_PROMPT as _SYSTEM_PROMPT
    from tradutordgames.tm_db import hash_text as _tm_hash_text
    from tradutordgames.tm_store import TMStore
    from tradutordgames.validators.base import (
        check_empty_translation,
        check_encoding,
        check_length_ratio,
        check_newlines,
    )
    _TDG_MODULES_OK = True
except Exception:  # pragma: no cover - ping/mcp_status continuam vivos
    _TDG_MODULES_OK = False

try:
    mcp = MCPServer(PROJECT_NAME, version=SERVER_VERSION)
except TypeError:  # pragma: no cover - fallback para o SDK v1
    mcp = MCPServer(PROJECT_NAME)

# Campos do CSV de scan — os mesmos do extrator (formato auditavel estavel).
_SCAN_FIELDS = [
    "item_id",
    "batch",
    "root",
    "file",
    "line",
    "extension",
    "encoding",
    "reason",
    "category",
    "priority",
    "source_key",
    "occurrences",
    "text",
]

# Mesmo limite padrao do CLI do extrator (--max-file-mb 25).
_MAX_FILE_MB = 25


# ---------------------------------------------------------------------------
# Utilidades de validacao de caminhos (somente leitura / sem traversal)
# ---------------------------------------------------------------------------


def _resolve_input_path(raw, label):
    """Resolve um caminho informado pelo chamador, sem permitir traversal.

    Regras:
      - entrada obrigatoria e nao vazia;
      - rejeita segmentos ``..`` no caminho cru (tentativa de traversal);
      - resolve para absoluto e exige existencia.
    Nao restringe o local de leitura: o chamador pode informar qualquer pasta
    de jogo; a gravacao das saidas e que fica sempre restrita a ``reports/``
    (ver ``_scan_output_base``).
    """
    if not isinstance(raw, str) or not raw.strip():
        raise _MCPToolError("%s: caminho ausente ou vazio" % label)
    norm = raw.strip().replace("\\", "/")
    if any(segment == ".." for segment in norm.split("/")):
        raise _MCPToolError(
            "%s: traversal (..) nao permitido neste caminho: %s" % (label, raw)
        )
    try:
        resolved = Path(raw.strip()).expanduser().resolve()
    except OSError as exc:  # pragma: no cover - caminho estruturalmente invalido
        raise _MCPToolError(
            "%s: caminho invalido: %s" % (label, exc)
        ) from exc
    if not resolved.exists():
        raise _MCPToolError(
            "%s: caminho nao existe: %s" % (label, resolved)
        )
    return resolved


def _resolve_scan_root(raw):
    """Valida a raiz do scan e devolve (scan_root, game_root)."""
    scan_root = _resolve_input_path(raw, "root")
    game_root = scan_root if scan_root.is_dir() else scan_root.parent
    return scan_root, game_root


def _resolve_existing_file(raw, label):
    """Valida um caminho de arquivo existente (ex.: JSONL de scan)."""
    path = _resolve_input_path(raw, label)
    if not path.is_file():
        raise _MCPToolError("%s: nao e um arquivo: %s" % (label, path))
    return path


# ---------------------------------------------------------------------------
# Utilidades de saida (trio auditavel em reports/, nunca no jogo)
# ---------------------------------------------------------------------------


def _scan_output_base(game_root):
    """Base (sem extensao) do trio csv/jsonl/summary em reports/mcp_scan/.

    Nunca cai dentro da pasta do jogo: e construida a partir da raiz do
    projeto. O nome do jogo e sanitizado para uso seguro em filesystem.
    """
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", str(Path(game_root).name or "jogo"))
    return PROJECT_ROOT / "reports" / "mcp_scan" / name / "scan"


def _parse_include_ext(raw):
    """Converte ``include_ext`` (ex.: "js,.dat") em conjunto de extensoes.

    Mesma semantica do ``--include-ext`` do extrator: extensoes adicionais
    somam ao conjunto padrao de TEXT_EXTENSIONS (que sempre e varrido).
    """
    extra = set()
    if not raw:
        return extra
    for part in re.split(r"[,\s;]+", raw.strip()):
        part = part.strip().lower()
        if not part:
            continue
        if not part.startswith("."):
            part = "." + part
        extra.add(part)
    return extra


# ---------------------------------------------------------------------------
# Utilidades de memoria de traducao (TM, sem LLM)
# ---------------------------------------------------------------------------


class _ReadonlyDbTM:
    """Adaptador minimo de leitura sobre o SQLite do host (SOMENTE LEITURA).

    Abre o ``*.sqlite`` existente com a URI ``file:...?mode=ro&immutable=1``:
    o SQLite trata o arquivo como imutavel e nao cria ``-wal``/``-shm``,
    nao roda seed nem DDL — nenhuma escrita em disco. Espelha o contrato de
    leitura do ``TranslationDB.lookup`` (consulta por hash) e devolve a
    primeira traducao. ``add_many`` existe so para satisfazer o contrato do
    ``ChainedTM`` e nunca deve ser chamado (esta etapa e somente leitura).

    Nota: por usar ``immutable=1``, um ``-wal`` com dados ainda nao
    checkpointados nao e lido (as TMs do pipeline sao fechadas com
    checkpoint automatico na ultima conexao, entao o arquivo principal
    costuma estar completo).
    """

    def __init__(self, db_path):
        self._conn = sqlite3.connect(
            "file:%s?mode=ro&immutable=1"
            % quote(str(Path(db_path).as_posix()), safe=":/"),
            uri=True,
        )
        self._conn.row_factory = sqlite3.Row

    def lookup(self, text):
        if not isinstance(text, str) or not text.strip():
            return None
        try:
            rows = self._conn.execute(
                "SELECT translated FROM entries WHERE hash = ?",
                (_tm_hash_text(text),),
            ).fetchall()
        except sqlite3.Error:
            # Arquivo corrompido/ilegivel: miss, sem derrubar a cadeia.
            return None
        for row in rows:
            if row["translated"]:
                return row["translated"]
        return None

    def add_many(self, pairs):  # pragma: no cover - nao usado nesta etapa
        raise RuntimeError("modo somente leitura: add_many nao esta disponivel")

    def close(self):
        self._conn.close()


def _sanitize_game_id(raw):
    """Sanitiza um game_id para uso seguro em caminhos/URIs (PRÉ-REQUISITO).

    Nunca usar um game_id do chamador direto em caminho de arquivo
    (``reports/tm/<game_id>.jsonl``) ou URI: isso permitiria traversal
    (``sub/../../outro``) e leitura/escrita fora do esperado. Regras:
      - entrada None/em-branco devolve "" (sem TM por-jogo);
      - rejeita segmentos ``.``/``..`` (traversal) e caminhos absolutos
        (separador inicial ou drive ``X:``);
      - aplica o padrao do extrator/``_scan_output_base``:
        ``re.sub(r"[^A-Za-z0-9._-]+", "_", ...)``.
    Devolve o id sanitizado ("" para entrada vazia).
    """
    if raw is None:
        return ""
    value = str(raw).strip()
    if not value:
        return ""
    norm = value.replace("\\", "/")
    if any(segment in (".", "..") for segment in norm.split("/")):
        raise _MCPToolError("game_id: traversal (. ou ..) nao permitido: %s" % raw)
    if value[0] in ("/", "\\") or (len(value) >= 2 and value[1] == ":"):
        raise _MCPToolError("game_id: caminho absoluto nao permitido: %s" % raw)
    return re.sub(r"[^A-Za-z0-9._-]+", "_", value)


def _build_tm_chain(game_id):
    """Monta a cadeia de memoria (db -> global -> jogo) sem escrever nada.

    A ordem segue o pipeline: SQLite do host, cache global, TM por-jogo.
    O SQLite so entra quando um arquivo ``*.sqlite`` ja existe em
    ``reports/tm`` e e aberto em modo SOMENTE LEITURA (URI
    ``file:...?mode=ro&immutable=1`` — sem ``-wal``/``-shm``, sem seed, sem
    DDL). Se o arquivo estiver corrompido ou ilegivel, a cadeia segue so
    com as TMs JSONL. Devolve ``(stores, chain)``.
    """
    tm_dir = PROJECT_ROOT / "reports" / "tm"
    stores = []  # lista de (store, origem)

    if tm_dir.is_dir():
        sqlite_files = sorted(tm_dir.glob("*.sqlite"))
        if sqlite_files:
            try:
                stores.append((_ReadonlyDbTM(sqlite_files[0]), "db"))
            except (sqlite3.Error, OSError):
                pass  # DB nao abre em somente leitura: cadeia segue com JSONL

    stores.append((TMStore(str(tm_dir / "global.jsonl")), "global"))
    game_id = _sanitize_game_id(game_id)
    if game_id:
        stores.append(
            (TMStore(str(tm_dir / ("%s.jsonl" % game_id))), "jogo:%s" % game_id)
        )

    if len(stores) > 1:
        chain = ChainedTM([store for store, _origem in stores])
    elif stores:
        chain = stores[0][0]
    else:
        chain = None
    return stores, chain


def _lookup_chain(chain, stores, text):
    """Consulta a cadeia e normaliza o retorno para (target, origem)."""
    if chain is None:
        return None, "desconhecida"
    raw = chain.lookup(text)
    if isinstance(raw, tuple):  # ChainedTM -> (target, indice_da_store)
        target, index = raw
        origem = stores[index][1] if 0 <= index < len(stores) else "desconhecida"
    else:  # store unica -> target ou None
        target, origem = raw, stores[0][1] if stores else "desconhecida"
    if not target:
        return None, origem
    return str(target), origem


def _close_stores(stores):
    for store, _origem in stores:
        close = getattr(store, "close", None)
        if callable(close):
            try:
                close()
            except Exception:  # pragma: no cover - best effort
                pass


# ---------------------------------------------------------------------------
# ETAPA 1 — ferramentas de saude/status
# ---------------------------------------------------------------------------


@mcp.tool()
def ping() -> str:
    """Health check: retorna "pong"."""
    return "pong"


@mcp.tool()
def mcp_status() -> dict:
    """Retorna projeto, versao do servidor e versao do SDK MCP instalado."""
    return {
        "project": PROJECT_NAME,
        "server_version": SERVER_VERSION,
        "mcp_sdk": "v2" if MCP_SDK_V2 else "v1 (fastmcp fallback)",
        "mcp_package_version": MCP_PACKAGE_VERSION,
        "tdg_modules": "ok" if _TDG_MODULES_OK else "indisponiveis",
    }


# ---------------------------------------------------------------------------
# ETAPA 2 — tools de leitura
# ---------------------------------------------------------------------------


@mcp.tool()
def scan_game(root: str, include_ext: str = "", batch_size: int = 500) -> dict:
    """Varre uma pasta de jogo em modo SOMENTE LEITURA e gera o trio auditavel.

    Embrulha ``scanner.iter_files`` e ``.scan_file``: nunca
    altera arquivos do jogo. Gera, dentro da raiz do projeto (nunca no jogo):

      reports/mcp_scan/<jogo>/scan.csv
      reports/mcp_scan/<jogo>/scan.jsonl
      reports/mcp_scan/<jogo>/scan.summary.md

    Arguments:
        root: caminho da pasta (ou arquivo) do jogo a varrer.
        include_ext: extensoes extras a varrer, separadas por virgula/espaco
            (ex.: "js, .dat"). O conjunto padrao (json, txt, rpy, ks, csv,
            yaml, xml, ini, lua, po, strings, ts, asset, yml) e sempre varrido.
        batch_size: numero de linhas por lote do agente (coluna ``batch``).

    Returns:
        dict com {csv, jsonl, summary_md, counts}.
    """
    if not _TDG_MODULES_OK:
        raise _MCPToolError("modulos internos indisponiveis (scripts/lib)")
    try:
        batch_size = max(1, int(batch_size))
    except (TypeError, ValueError):
        raise _MCPToolError("batch_size: esperado inteiro positivo")

    scan_root, game_root = _resolve_scan_root(root)
    extensions = set(_ext.TEXT_EXTENSIONS) | _parse_include_ext(include_ext)
    out_base = _scan_output_base(game_root)

    # Garantia de "nunca escrever no jogo": a saida jamais pode cair dentro
    # da arvore varrida (cobre o caso de varrer a propria raiz do projeto).
    if out_base.is_relative_to(game_root):
        raise _MCPToolError(
            "a saida do scan cairia dentro da arvore varrida; informe uma "
            "pasta de jogo que nao contenha reports/ (root=%s)" % game_root
        )

    rows = []
    files_scanned = 0
    for path in _ext.iter_files(scan_root):
        if not path.is_file():
            continue
        if path.suffix.lower() not in extensions:
            continue
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if size > _MAX_FILE_MB * 1024 * 1024:
            continue
        if _ext.is_probably_binary(path):
            continue
        files_scanned += 1
        rows.extend(
            _ext.scan_file(path, game_root if game_root.is_dir() else path.parent)
        )

    rows, plugin_js_ignored = _ext.apply_plugin_js_mode(rows, "jp-dense")
    raw_entries = len(rows)
    rows.sort(
        key=lambda row: (
            -int(row["priority"]),
            row["file"],
            int(row["line"]),
            row["source_key"],
        )
    )
    for index, row in enumerate(rows, 1):
        row["item_id"] = "T%06d" % index
        row["batch"] = "B%04d" % ((index - 1) // batch_size + 1)
        row.setdefault("occurrences", 1)

    csv_path, jsonl_path, summary_path = _ext.output_paths(out_base)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=_SCAN_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    with jsonl_path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    _ext.write_summary(summary_path, rows, raw_entries, plugin_js_ignored)

    batches = sum(1 for index in range(1, len(rows) + 1, batch_size)) if rows else 0
    return {
        "csv": str(csv_path),
        "jsonl": str(jsonl_path),
        "summary_md": str(summary_path),
        "counts": {
            "entries": len(rows),
            "raw_entries": raw_entries,
            "files_scanned": files_scanned,
            "batches": batches,
            "plugin_js_ignored": plugin_js_ignored,
        },
    }


@mcp.tool()
def tm_lookup(texts: list[str], game_id: str = "") -> dict:
    """Consulta a memoria de traducao (TM) SEM chamar LLM.

    Embrulha ``TMStore``/``ChainedTM`` e o SQLite do host (aberto em
    somente leitura, espelhando o contrato de ``TranslationDB.lookup``).
    A cadeia segue o pipeline: SQLite do host (se existir em reports/tm),
    cache global (reports/tm/global.jsonl) e TM por-jogo
    (reports/tm/<game_id>.jsonl). Consulta somente leitura — nenhum
    arquivo e criado ou modificado.

    Arguments:
        texts: lista de textos-origem a procurar (chave exata apos strip()).
        game_id: id do jogo para incluir a TM por-jogo na cadeia (opcional).

    Returns:
        dict com {hits: [{source, target, origem}]}.
    """
    if not _TDG_MODULES_OK:
        raise _MCPToolError("modulos internos indisponiveis (scripts/lib)")
    if not isinstance(texts, (list, tuple)):
        raise _MCPToolError("texts: esperada lista de strings")

    stores, chain = _build_tm_chain(game_id or "")
    try:
        hits = []
        for text in texts:
            if not isinstance(text, str) or not text.strip():
                continue
            target, origem = _lookup_chain(chain, stores, text)
            if target is None:
                continue
            hits.append({"source": text.strip(), "target": target, "origem": origem})
        return {"hits": hits}
    finally:
        _close_stores(stores)


@mcp.tool()
def preview_pending(scan: str, threshold: int = 3) -> dict:
    """Preve o que o chat precisara traduzir, SEM tokens e SEM LLM.

    Embrulha ``pipeline.classify_lowcost`` (modo low-cost) sobre
    um JSONL de scan gerado por ``scan_game``. Textos com hit na TM sao
    marcados tm_hit; o restante vai para ``pendencias`` (o que o chat
    traduzira), agrupado em lotes. Nenhum arquivo e gravado.

    Arguments:
        scan: caminho do JSONL de scan (ex.: reports/mcp_scan/<jogo>/scan.jsonl).
        threshold: ocorrencias minimas para um texto repetido ser
            considerado de alto impacto.

    Returns:
        dict com {pendencias, lotes, low_cost_report}.
    """
    if not _TDG_MODULES_OK:
        raise _MCPToolError("modulos internos indisponiveis (scripts/lib)")
    try:
        threshold = max(1, int(threshold))
    except (TypeError, ValueError):
        raise _MCPToolError("threshold: esperado inteiro positivo")

    scan_path = _resolve_existing_file(scan, "scan")
    tgt = _require_translate_game_text()
    rows, skipped = tgt.load_rows(str(scan_path))
    if not rows:
        raise _MCPToolError(
            "scan: nenhuma linha valida no arquivo %s" % scan_path
        )

    root = tgt.derive_root(rows)
    game_id = _sanitize_game_id(Path(root).name if root else "") or "scan"
    stores, tm = _build_tm_chain(game_id)
    try:
        to_translate, skip_items, tm_hits = tgt.classify_lowcost(rows, tm, threshold)

        pendencias = []
        for rec in to_translate:
            row = rec["row"]
            pendencias.append(
                {
                    "item_id": str(row.get("item_id") or ""),
                    "file": str(row.get("file") or ""),
                    "line": row.get("line", 0),
                    "source_key": str(row.get("source_key") or ""),
                    "priority": row.get("priority", ""),
                    "text": str(rec["key"]),
                    "reasons": list(rec["reasons"]),
                    "batch": str(row.get("batch") or ""),
                    "occurrences": row.get("occurrences", 1),
                }
            )

        lots = {}
        for pend in pendencias:
            lots.setdefault(pend["batch"] or "TODOS", []).append(pend["item_id"])
        lotes = [
            {"batch": name, "total": len(item_ids), "itens": item_ids}
            for name, item_ids in sorted(lots.items())
        ]

        low_cost_report = {
            "threshold": threshold,
            "total_rows": len(rows),
            "pendencias": len(pendencias),
            "tm_hits": len(tm_hits),
            "skip": len(skip_items),
            "skipped_invalid": skipped,
            "game_id": game_id,
        }
        return {
            "pendencias": pendencias,
            "lotes": lotes,
            "low_cost_report": low_cost_report,
        }
    finally:
        _close_stores(stores)


@mcp.tool()
def validate_pair(source: str, translated: str, engine: str = "") -> dict:
    """Valida um par origem/traducao preservando placeholders e markup.

    Embrulha ``placeholders.validate_pair`` e as validacoes base do
    validador (traducao vazia, encoding, quebras de linha e razao de
    tamanho). Nao reescreve nada: apenas aprova/rejeita o par.

    Arguments:
        source: texto original extraido do jogo.
        translated: traducao proposta (feita pelo chat).
        engine: reservado para validadores por adapter em etapas futuras
            (host config); nesta etapa a validacao usa a suite base.

    Returns:
        dict com {ok, errors, warnings}.
    """
    if not _TDG_MODULES_OK:
        raise _MCPToolError("modulos internos indisponiveis (scripts/lib)")
    if not isinstance(source, str) or not isinstance(translated, str):
        raise _MCPToolError("source/translated: esperadas strings")

    errors: list[str] = []
    warnings: list[str] = []

    # 1) placeholders.validate_pair (exigencia da etapa)
    ok, notes = _validate_pair(source, translated)
    if not ok:
        for note in notes:
            if note not in errors:
                errors.append(note)

    # 2) validacoes base (dedupe: validate_pair ja cobre vazio/placeholders)
    for checker in (
        check_empty_translation,
        check_encoding,
        check_newlines,
        check_length_ratio,
    ):
        result = checker(source, translated)
        for error in result.errors:
            if error not in errors:
                errors.append(error)
        for warning in result.warnings:
            if warning not in warnings:
                warnings.append(warning)

    return {"ok": not errors, "errors": errors, "warnings": warnings}


def _require_translate_game_text():
    """Importa (lazy) o modulo do pipeline usado pelo preview_pending."""
    try:
        from tradutordgames import pipeline as _tgt  # noqa: PLC0415
        return _tgt
    except Exception as exc:  # pragma: no cover
        raise _MCPToolError(
            "modulo tradutordgames.pipeline indisponivel: %s" % exc
        ) from exc


# ---------------------------------------------------------------------------
# ETAPA 3 — apply/restore com gate + resources + prompt
# ---------------------------------------------------------------------------


def _require_apply_module():
    """Importa (lazy) o ``appliers`` e valida a presenca do modulo.

    O apply real embrulha ``cmd_apply``; ``apply_to_copy`` (motor de copias
    do pipeline) e apenas IMPORTADO/REFERENCIADO por esta tool — a escrita
    nos arquivos do jogo exige a flag explicita (dry-run default = recusa).
    """
    try:
        from tradutordgames import appliers as _appliers  # noqa: PLC0415
        return _appliers
    except Exception as exc:  # pragma: no cover
        raise _MCPToolError(
            "modulo tradutordgames.appliers indisponivel: %s" % exc
        ) from exc


def _command_result_payload(result, extra=None):
    """Normaliza um CommandResult do pipeline para dict serializavel."""
    payload = {
        "exit_code": int(result.exit_code),
        "counts": dict(result.counts or {}),
        "artifacts": [
            {"kind": kind, "path": str(path)}
            for kind, path in (result.artifacts or [])
        ],
        "message": result.message,
    }
    if extra:
        payload.update(extra)
    return payload


def _capture_stdout(callable_):
    """Executa ``callable_`` capturando o stdout (protege o transporte stdio).

    Os comandos do pipeline imprimem progresso/notas no stdout; em um
    servidor MCP o stdout e o transporte do protocolo, entao o wrapper
    desvia a saida para um buffer e a devolve como texto no payload.
    """
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        result = callable_()
    return result, buffer.getvalue()


@mcp.tool()
def apply_files(
    translated_dir: str,
    game_root: str,
    i_approve_write_game_files: bool = False,
) -> dict:
    """Aplica traducoes sobre o jogo com gate explicito (dry-run por padrao).

    Embrulha ``pipeline.cmd_apply`` e referencia (importa)
    ``appliers.apply_to_copy`` — o motor de copias do pipeline. Sem
    ``i_approve_write_game_files`` (default) a tool RECUSA e NADA e escrito,
    espelhando o exit 3 do cmd_apply (dry-run). Com a flag, gera backup
    ``.bak`` byte-identico e ``applied_manifest.json`` em ``translated_dir``
    ANTES da primeira escrita no jogo (reapply idempotente: hash atual deve
    conferir com ``sha256_before``; arquivo modificado externamente e
    abortado sem escrita). Trava de raiz: ``game_root`` nunca pode ser a
    raiz do projeto e ``translated_dir`` nao pode ser a propria raiz do jogo,
    estar dentro de ``game_root`` nem conter ``game_root``. O stdout do
        comando e capturado (protect do transporte stdio).

    Arguments:

        translated_dir: pasta com as copias traduzidas do jogo (geradas
            pelo pipeline/chat).
        game_root: raiz do jogo que recebera as traducoes.
        i_approve_write_game_files: autorizacao explicita do dev para
            escrever nos arquivos do jogo (default False = recusa/dry-run).

    Returns:
        dict com {exit_code, counts, artifacts, message, manifest, output}.
    """
    if not _TDG_MODULES_OK:
        raise _MCPToolError("modulos internos indisponiveis (scripts/lib)")
    if not isinstance(translated_dir, str) or not str(translated_dir or "").strip():
        raise _MCPToolError("translated_dir: caminho ausente ou vazio")
    if not isinstance(game_root, str) or not str(game_root or "").strip():
        raise _MCPToolError("game_root: caminho ausente ou vazio")
    _require_apply_module()  # appliers importado/referenciado (presenca valida)

    out_path = _resolve_input_path(translated_dir, "translated_dir")
    if not out_path.is_dir():
        raise _MCPToolError("translated_dir: nao e uma pasta: %s" % out_path)
    game_path = _resolve_input_path(game_root, "game_root")
    if not game_path.is_dir():
        raise _MCPToolError("game_root: nao e uma pasta: %s" % game_path)

    # Trava de raiz: nunca aplicar sobre o proprio projeto, nem sobre a
    # propria pasta traduzida.
    if game_path == PROJECT_ROOT:
        raise _MCPToolError(
            "trava de raiz: nao e permitido aplicar sobre a raiz do projeto (%s)"
            % PROJECT_ROOT
        )
    if game_path == out_path:
        raise _MCPToolError(
            "trava de raiz: translated_dir nao pode ser a propria raiz do jogo"
        )
    if out_path.is_relative_to(game_path):
        raise _MCPToolError(
            "trava de raiz: translated_dir nao pode estar dentro de game_root"
        )
    if game_path.is_relative_to(out_path):
        raise _MCPToolError(
            "trava de raiz: game_root nao pode estar dentro de translated_dir"
        )

    if not i_approve_write_game_files:
        raise _MCPToolError(
            "escrita nos arquivos do jogo exige i_approve_write_game_files=true; "
            "nada foi gravado (dry-run; espelha exit 3 do cmd_apply)"
        )

    result, output = _capture_stdout(
        lambda: _require_translate_game_text().cmd_apply(
            str(out_path), str(game_path), True, return_result=True
        )
    )
    payload = _command_result_payload(result)
    manifest = next(
        (
            str(path)
            for kind, path in (result.artifacts or [])
            if kind == "appliedManifest"
        ),
        None,
    )
    if manifest:
        payload["manifest"] = manifest
    payload["output"] = output
    return payload


@mcp.tool()
def restore(
    manifest: str,
    i_approve_write_game_files: bool = False,
) -> dict:
    """Restaura backups .bak a partir do applied_manifest.json (sha256).

    Embrulha ``pipeline.cmd_restore``: valida TODOS os backups
    em memoria (sha256 confere com ``sha256_before`` registrado no
    manifesto) antes da primeira escrita no jogo e registra o hash apos a
    restauracao por arquivo (``restored``). O .bak e preservado. O stdout
    do comando e capturado (protecao do transporte stdio). Sem
    ``i_approve_write_game_files`` a tool recusa e nada e gravado.

    Arguments:
        manifest: caminho do applied_manifest.json gerado por apply_files.
        i_approve_write_game_files: autorizacao explicita do dev para
            escrever nos arquivos do jogo (default False = recusa/dry-run).

    Returns:
        dict com {exit_code, counts, artifacts, message, output, restored}.
    """
    if not _TDG_MODULES_OK:
        raise _MCPToolError("modulos internos indisponiveis (scripts/lib)")
    manifest_path = _resolve_existing_file(manifest, "manifest")

    if not i_approve_write_game_files:
        raise _MCPToolError(
            "escrita nos arquivos do jogo exige i_approve_write_game_files=true; "
            "nada foi gravado (dry-run; restore tambem exige aprovacao explicita)"
        )

    result, output = _capture_stdout(
        lambda: _require_translate_game_text().cmd_restore(
            str(manifest_path), return_result=True
        )
    )
    restored = []
    try:
        doc = json.loads(manifest_path.read_text(encoding="utf-8"))
        restored = doc.get("restored") or []
    except (OSError, ValueError):  # pragma: no cover - manifesto ilegivel
        restored = []
    return _command_result_payload(
        result, {"output": output, "restored": restored}
    )


# --- Resources: leitura dos artefatos ja gerados (nunca escrevem) --------


@mcp.resource(
    "scan://{jogo}/report",
    description="JSONL de scan ja gerado pelo scan_game (reports/mcp_scan/<jogo>/scan.jsonl)",
)
def scan_report(jogo: str) -> str:
    """Le ``reports/mcp_scan/<jogo>/scan.jsonl`` (trio auditavel do scan).

    O parametro ``jogo`` e sanitizado com o MESMO padrao do game_id
    (``re.sub(r"[^A-Za-z0-9._-]+", "_", ...)`` + rejeicao de ``..`` e
    absolutos) antes de virar caminho — sem traversal.
    """
    game_id = _sanitize_game_id(jogo)
    if not game_id:
        raise _MCPToolError("scan://...: jogo ausente ou invalido")
    path = PROJECT_ROOT / "reports" / "mcp_scan" / game_id / "scan.jsonl"
    if not path.is_file():
        raise _MCPToolError(
            "scan://%s/report: scan.jsonl nao encontrado (rode scan_game primeiro): %s"
            % (game_id, path)
        )
    return path.read_text(encoding="utf-8")


@mcp.resource(
    "tm://global",
    description="Cache global de traducao (reports/tm/global.jsonl)",
)
def tm_global() -> str:
    """Le ``reports/tm/global.jsonl`` (cache global entre jogos)."""
    path = PROJECT_ROOT / "reports" / "tm" / "global.jsonl"
    if not path.is_file():
        raise _MCPToolError("tm://global: arquivo nao encontrado: %s" % path)
    return path.read_text(encoding="utf-8")


@mcp.resource(
    "tm://{jogo}",
    description="Memoria de traducao por-jogo (reports/tm/<jogo>.jsonl)",
)
def tm_jogo(jogo: str) -> str:
    """Le ``reports/tm/<jogo>.jsonl`` (TM por-jogo).

    O parametro ``jogo`` e sanitizado com o MESMO padrao do game_id antes
    de virar caminho — sem traversal.
    """
    game_id = _sanitize_game_id(jogo)
    if not game_id:
        raise _MCPToolError("tm://...: jogo ausente ou invalido")
    path = PROJECT_ROOT / "reports" / "tm" / ("%s.jsonl" % game_id)
    if not path.is_file():
        raise _MCPToolError("tm://%s: arquivo nao encontrado: %s" % (game_id, path))
    return path.read_text(encoding="utf-8")


# --- Prompt: traducao de chunk sem chamar LLM ----------------------------


def _parse_prompt_texts(raw):
    """Converte o argumento ``texts`` (JSON array ou linhas) em lista."""
    if not isinstance(raw, str) or not raw.strip():
        raise _MCPToolError("texts: esperado JSON array de strings ou linhas")
    value = raw.strip()
    if value.startswith("["):
        try:
            parsed = json.loads(value)
        except ValueError as exc:
            raise _MCPToolError("texts: JSON invalido: %s" % exc)
        if not isinstance(parsed, list) or not all(
            isinstance(item, str) for item in parsed
        ):
            raise _MCPToolError("texts: esperado JSON array de strings")
        return [item for item in parsed if item.strip()]
    return [line.strip() for line in value.splitlines() if line.strip()]


@mcp.prompt()
def translate_chunk(texts: str, game_id: str = "") -> list:
    """Prompt de traducao de um chunk (SYSTEM_PROMPT atual + anti-colchetes).

    Monta as mensagens para o chat traduzir um lote do scan SEM chamar LLM:
    a mensagem 0 embute o ``SYSTEM_PROMPT`` atual do motor (preservar
    placeholders/markup/tags: {}, %s, \\n, [tags], <tags>, \\N; nunca
    embrulhar nomes proprios em colchetes) e a mensagem 1 lista os textos
    numerados do chunk com o id do jogo. ``texts`` aceita um JSON array de
    strings ou linhas separadas por quebra (uma por item).

    Arguments:
        texts: chunk de textos a traduzir (JSON array ou linhas).
        game_id: id do jogo (opcional; sanitizado, entra no cabecalho).

    Returns:
        lista de mensagens [{role: user, content: {type: text, text}}].
    """
    if not _TDG_MODULES_OK:
        raise _MCPToolError("modulos internos indisponiveis (scripts/lib)")
    items = _parse_prompt_texts(texts)
    if not items:
        raise _MCPToolError("texts: chunk vazio (nenhum texto para traduzir)")
    game_label = _sanitize_game_id(game_id) or "desconhecido"
    instructions = (
        "SISTEMA (motor do pipeline):\n"
        + _SYSTEM_PROMPT
        + "\n\nRegras obrigatorias deste projeto:\n"
        "- Preserve TODOS os placeholders, markup e tags exatamente como no "
        "original ({}, %s, %d, \\n, [tags], <tags>, \\N).\n"
        "- NAO embrulhe nomes proprios em colchetes; renderize nomes em "
        "romaji/ingles sem nenhum colchete.\n"
        "- Devolva SOMENTE as traducoes, uma por linha, na MESMA ordem."
    )
    numbered = "\n".join(
        "%d. %s" % (index, item) for index, item in enumerate(items, 1)
    )
    user = "Jogo: %s\nChunk (traduza uma linha por item, mesma ordem):\n%s" % (
        game_label,
        numbered,
    )
    return [
        {"role": "user", "content": {"type": "text", "text": instructions}},
        {"role": "user", "content": {"type": "text", "text": user}},
    ]


# ETAPA 4 — tools de emulador (melonDS) + resource/prompt de validacao em
# tela. Registrado AQUI (e nao no topo) para as tools ficarem no fim da
# lista; as regras do agente moram em docs/REGRAS_AGENTE_JOGO.md.
_register_emu_tools(mcp)


def main():
    """Ponto de entrada do servidor MCP (transporte stdio).

    Usado pelo entry point ``tradutordgames-mcp`` do pyproject.toml e tambem
    por ``python -m tradutordgames.mcp_server.server``. Nao le argumentos: o
    cliente MCP conversa pelo stdin/stdout, que NAO pode ser poluido por logs.
    """
    mcp.run()


if __name__ == "__main__":
    main()