# -*- coding: utf-8 -*-
"""CLI worker de traducao do TradutorDGames (Fase 2 do plano aprovado).

Fluxo principal (traducao) -- NUNCA escreve fora da pasta ``--out-dir``::

    python -m tradutordgames.pipeline <scan.jsonl> --out-dir reports/translated/<jogo>
        [--tm reports/tm/<jogo>.jsonl] [--tm-global reports/tm/global.jsonl]
        [--engine-url URL] [--engine-model M]
        [--chunk-size N] [--dry-run] [--limit N]

Com ``--tm-global`` a consulta usa a cadeia de memorias [global,
por-jogo] (ChainedTM): um texto ja traduzido em qualquer jogo anterior
nao vai ao motor. Pares novos (status llm) gravam nas DUAS memorias; na
global o campo ``file`` recebe o prefixo ``<id_do_jogo>::`` (nome da
pasta de saida) para auditoria. Sem ``--tm-global`` o comportamento e
identico ao anterior (so TM por-jogo).

Carrega o JSONL do extrator de forma tolerante (linha invalida e ignorada e
contada), agrupa textos unicos, consulta a memoria de traducao primeiro,
envia apenas os faltantes ao motor compativel com OpenAI (modo resiliente:
falha isolada de um chunk nao derruba os demais itens), aplica as
traducoes gerando COPIAS dos arquivos do jogo em ``--out-dir`` e grava os
relatorios ``translation_report.csv`` e ``translation_report.md``. Pares
novos traduzidos pelo motor entram na memoria via ``add_many``.

Subcomandos protegidos (escrevem na arvore do JOGO)::

    python -m tradutordgames.pipeline apply --translated-dir reports/translated/<jogo> \
        --game-root <pasta_do_jogo> --i-approve-write-game-files
    python -m tradutordgames.pipeline restore --manifest .../applied_manifest.json

Sem a flag de aprovacao o ``apply`` sai com codigo 3 sem escrever nada.
Com a flag, cria ``<original>.bak`` byte-identico antes de sobrescrever e
grava ``applied_manifest.json`` antes da primeira escrita. O ``restore``
copia cada ``.bak`` de volta, valida o sha256 e registra ``restored`` no
mesmo manifesto preservando os backups. Reaplicar sobre ``.bak`` existente
e idempotente quando o jogo segue no estado protegido (hash igual ao
registrado); arquivo alterado externamente e abortado com nota. Se nada
for escrito por causa desses abortos, o apply sai com codigo 4.

Os caminhos ``bak`` sao comparados e gravados em forma ABSOLUTA canonica
(``Path.resolve`` + ``normcase``), entao rodar o apply com ``--game-root``
relativo ou absoluto chega no mesmo registro. Ao abrir um manifesto antigo
com entradas duplicadas (``bak`` relativo e absoluto do mesmo arquivo), ele
e regravado normalizado e deduplicado mantendo a entrada mais recente,
preservando ``created`` e o bloco ``restored`` intocados.

Subcomando retry (re-traduz itens de um relatorio existente)::

    python -m tradutordgames.pipeline retry --scan <scan.jsonl> \
        --out-dir reports/translated/<jogo> [--statuses failed,needs_review] \
        [--force-engine] [--tm ...] [--tm-global ...]

Le o ``translation_report.csv`` da pasta de saida, seleciona os
``item_id`` cujo status esta no conjunto informado, filtra as linhas do
scan por esses ids e roda o fluxo normal apenas com elas, regravando
CSV/MD ao final. Com ``--force-engine`` a memoria de traducao e
bypassada; sem ele vale a cadeia normal (global antes da por-jogo).
CSV ausente na pasta de saida sai com codigo 2 sem escrever nada.

Subcomando no-tokens (gera pacote sem chamar LLM)::

    python -m tradutordgames.pipeline no-tokens --scan <scan.jsonl> \
        --out-dir <dir> --engine-name <nome> \
        [--tm <path>] [--tm-global <path>]

Le o scan, consulta a cadeia de TM e grava CSV com status tm_hit ou
pending. Gera ``pendencias.md`` com os textos que precisam de traducao.
Exit code: 0 se todos traduzidos, 1 se ha pendencias.

Subcomando low-cost (traducao seletiva)::

    python -m tradutordgames.pipeline low-cost --scan <scan.jsonl> \
        --out-dir <dir> [--threshold N] [--chunk-size N] \
        [--engine-url ...] [--tm ...] [--tm-global ...]

Filtra textos: novos, repetidos >= threshold ou CJK denso sao enviados
ao LLM. Hit no TM vai direto. Resto e skip. Gera CSV e MD.

Codigos de saida: 0 ok | 2 entrada invalida | 3 sem aprovacao |
4 nada aplicado (protegido).
Mensagens em pt-BR sem acento. Somente biblioteca padrao.
"""

import argparse
import csv
import hashlib
import inspect
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from tradutordgames import appliers
from tradutordgames.errors import TranslationError
from tradutordgames.events import add_events_jsonl_argument, writer_from_args
from tradutordgames.global_tm import ChainedTM, with_global_file_prefix
from tradutordgames.llm_engine import OpenAICompatEngine, normalize_engine_base_url
from tradutordgames.name_repair import strip_spurious_brackets
from tradutordgames.prompt import NOTE_DIVERGENT, NOTE_UNAVAILABLE
from tradutordgames.tm_db import TranslationDB, hash_text as tm_hash_text
from tradutordgames.tm_store import TMStore

__all__ = ["main", "run_translate", "classify_lowcost", "cmd_discover_models"]

DEFAULT_ENGINE_URL = "http://localhost:11434/v1"
DEFAULT_ENGINE_MODEL = "qwen2.5:7b-instruct"

# Nota curta gravada no relatorio para item cujo chunk unitario falhou apos
# a subdivisao resiliente por divergencia de protocolo (alias da nota do
# engine, para nao duplicar texto). Falha de servidor usa NOTE_UNAVAILABLE.
RESILIENT_FAIL_NOTE = NOTE_DIVERGENT

MIN_CHUNK_SIZE = 1
MAX_CHUNK_SIZE = 50
DEFAULT_CHUNK_SIZE = 10

REPORT_CSV = "translation_report.csv"
REPORT_MD = "translation_report.md"
MANIFEST_NAME = "applied_manifest.json"
NON_GAME_FILES = frozenset({REPORT_CSV, REPORT_MD, MANIFEST_NAME})
# Pastas de artefatos do pipeline que podem ficar ao lado da copia traduzida.
# Nao sao conteudo do jogo e nunca podem ser copiadas para a arvore dele.
NON_GAME_DIRS = frozenset({"_mcp_chunks"})
STATUS_ORDER = ("tm_hit", "llm", "needs_review", "failed")
CSV_FIELDS = [
    "item_id",
    "status",
    "file",
    "line",
    "source_key",
    "source",
    "translated",
    "notes",
]


class CliError(Exception):
    """Erro de entrada com codigo de saida associado."""

    def __init__(self, message, exit_code=2):
        super().__init__(message)
        self.exit_code = exit_code


class SQLiteTM:
    """Adapter opt-in para o indice SQLite fornecido pelo host Rust."""

    def __init__(self, db_path, rows, game_root, engine_name=None):
        self._db = TranslationDB(db_path)
        canonical_root = str(Path(game_root).resolve())
        self.game_id = tm_hash_text(canonical_root)
        detected_engine = next(
            (
                str(row.get("engine") or "").strip()
                for row in rows
                if str(row.get("engine") or "").strip()
            ),
            "",
        )
        self.engine = str(engine_name or detected_engine or "unknown")

    def lookup(self, source):
        matches = self._db.lookup(tm_hash_text(source))
        translated = [row for row in matches if row.get("translated")]
        for row in translated:
            if row.get("game_id") == self.game_id:
                return row["translated"]
        return translated[0]["translated"] if translated else None

    def add_many(self, records):
        for record in records:
            source = str(record.get("source") or "")
            if not source:
                continue
            self._db.upsert(
                {
                    "engine": self.engine,
                    "game_id": self.game_id,
                    "file": str(record.get("file") or ""),
                    "source_key": str(
                        record.get("item_id") or tm_hash_text(source)
                    ),
                    "original": source,
                    "translated": record.get("target"),
                    "status": "llm" if record.get("target") else "pending",
                }
            )

    def close(self):
        self._db.close()


@dataclass
class CommandResult:
    """Structured CLI result while preserving legacy integer return values."""

    exit_code: int
    counts: dict
    artifacts: list
    message: str | None = None


def _legacy_or_result(result, return_result):
    return result if return_result else result.exit_code


def _emit_command_result(events, result, emit_artifacts=True):
    if result.exit_code == 0:
        if emit_artifacts:
            for kind, path in result.artifacts:
                events.emit("artifact", kind=kind, path=str(path))
        events.emit("summary", outcome="succeeded", counts=result.counts)
        return
    if emit_artifacts:
        for kind, path in result.artifacts:
            events.emit("artifact", kind=kind, path=str(path))
    events.emit(
        "error",
        exitCode=result.exit_code,
        message=result.message or "Comando terminou sem sucesso.",
    )


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------


def _ascii(text):
    return str(text).encode("ascii", "replace").decode("ascii")


def _now_iso():
    return datetime.now().isoformat(timespec="seconds")


def _make_progress_printer(events=None):
    """Cria emissor ``PROGRESS i/N`` incremental, sem repeticoes seguidas.

    O emissor ignora pares ``(done, total)`` identicos ao ultimo emitido
    (o engine e a conclusao do lote podem reportar o mesmo valor) e usa
    ``flush=True`` para o stdout chegar imediato ao consumidor do processo
    (painel Tk), mesmo quando o subprocess roda com stdout em pipe.
    """
    state = {"last": None}

    def emit(done, total):
        marker = (done, total)
        if state["last"] == marker:
            return
        state["last"] = marker
        print("PROGRESS %d/%d" % (done, total), flush=True)
        if events is not None:
            events.emit("progress", completed=done, total=total)

    return emit


def _accepts_kwarg(func, name):
    """True se ``func`` aceita o kwarg opcional ``name``."""
    if not callable(func):
        return False
    try:
        params = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return False
    return name in params


def _supports_on_progress(func):
    """True se ``func`` aceita o kwarg opcional ``on_progress``."""
    return _accepts_kwarg(func, "on_progress")


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def _atomic_write_text(path, text):
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _safe_game_path(game_root, rel_file):
    parts = [p for p in str(rel_file).replace("\\", "/").split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts) or ":" in parts[0]:
        return None
    candidate = Path(game_root).joinpath(*parts)
    try:
        candidate.resolve().relative_to(Path(game_root).resolve())
    except ValueError:
        return None
    return candidate


# ---------------------------------------------------------------------------
# Carga tolerante do scan
# ---------------------------------------------------------------------------


def load_rows(scan_path):
    """Le o JSONL do extrator; linha invalida e ignorada e contada.

    Linha valida = objeto JSON com ``item_id``, ``file`` e ``text`` nao
    vazios apos strip(). Linhas em branco sao puladas sem contagem.
    """
    rows = []
    skipped = 0
    with open(scan_path, "r", encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                skipped += 1
                continue
            if not isinstance(row, dict):
                skipped += 1
                continue
            valid = True
            for field in ("item_id", "file", "text"):
                value = row.get(field)
                if not isinstance(value, str) or not value.strip():
                    valid = False
                    break
            if valid:
                rows.append(row)
            else:
                skipped += 1
    return rows, skipped


def derive_root(rows):
    """Deriva a raiz do jogo a partir do campo ``root`` mais comum."""
    counter = Counter(
        str(row.get("root")).strip()
        for row in rows
        if isinstance(row.get("root"), str) and str(row.get("root")).strip()
    )
    if not counter:
        return None
    return Path(counter.most_common(1)[0][0])


# ---------------------------------------------------------------------------
# Modo low-cost: classificacao de textos
# ---------------------------------------------------------------------------

# Ranges Unicode para CJK Unified Ideographs, extensoes e kana.
_CJK_RANGES = (
    (0x4E00, 0x9FFF),    # CJK Unified Ideographs
    (0x3400, 0x4DBF),    # CJK Extension A
    (0xF900, 0xFAFF),    # CJK Compatibility Ideographs
    (0x20000, 0x2A6DF),  # CJK Extension B
    (0x2A700, 0x2B73F),  # CJK Extension C
    (0x2B740, 0x2B81F),  # CJK Extension D
    (0x2B820, 0x2CEAF),  # CJK Extension E
    (0x2CEB0, 0x2EBEF),  # CJK Extension F
    (0x30000, 0x3134F),  # CJK Extension G
    (0x31350, 0x323AF),  # CJK Extension H
    (0x3040, 0x309F),    # Hiragana
    (0x30A0, 0x30FF),    # Katakana
    (0x31F0, 0x31FF),    # Katakana Phonetic Extensions
    (0xFF65, 0xFF9F),    # Halfwidth Katakana
)


def _cjk_dense_ratio(text):
    """Razao de caracteres CJK em relacao ao total de caracteres visiveis.

    Ignora espacos e pontuacao ASCII comum (, . ! ? ; :). Valor de 0.0
    (nenhum CJK) a 1.0 (todos os caracteres sao CJK).
    """
    if not isinstance(text, str) or not text:
        return 0.0
    cjk_count = 0
    visible_count = 0
    for ch in text:
        cp = ord(ch)
        is_cjk = any(lo <= cp <= hi for lo, hi in _CJK_RANGES)
        if is_cjk:
            cjk_count += 1
            visible_count += 1
        elif ch.strip():  # nao-espaco
            visible_count += 1
    if visible_count == 0:
        return 0.0
    return cjk_count / visible_count


def classify_lowcost(rows, tm_store_or_chained, threshold=3):
    """Classifica textos para modo low-cost (sem enviar tudo ao LLM).

    Devolve ``(to_translate, skip, tm_hits)``:
    - ``to_translate``: textos novos OU repetidos >= threshold OU CJK denso
      (> 0.5); precisam de traducao via LLM.
    - ``skip``: textos com hit no TM mas que NAO atendem criterios de alto
      impacto (traducao opcional, baixa prioridade); mantem o TM hit.
    - ``tm_hits``: textos com hit que ja tem traducao pronta.

    ``tm_store_or_chained`` pode ser ``TMStore``, ``ChainedTM`` ou ``None``.
    ``threshold`` e o numero minimo de ocorrencias no scan para considerar
    um texto "repetido de alto impacto".
    """
    # Contagem de ocorrencias por texto normalizado (strip)
    text_counter = Counter()
    for row in rows:
        key = str(row.get("text") or "").strip()
        if key:
            text_counter[key] += 1

    to_translate = []  # dicts com row + motivo
    skip = []          # dicts com row
    tm_hits = []       # dicts com row + translated

    seen_keys = set()
    for row in rows:
        key = str(row.get("text") or "").strip()
        if not key:
            continue
        # Dedupe por chave: processa so a primeira ocorrencia
        if key in seen_keys:
            continue
        seen_keys.add(key)

        # Consulta TM
        hit = None
        if tm_store_or_chained is not None:
            raw_hit = tm_store_or_chained.lookup(key)
            if isinstance(raw_hit, tuple):
                hit = raw_hit[0] if raw_hit[0] else None
            else:
                hit = raw_hit

        if hit:
            tm_hits.append({"row": row, "translated": hit, "key": key})
            continue

        # Sem hit: criterios para enviar ao LLM
        repeat_count = text_counter.get(key, 0)
        cjk_ratio = _cjk_dense_ratio(key)
        reasons = []
        if repeat_count >= threshold:
            reasons.append("repetido_%d" % repeat_count)
        if cjk_ratio > 0.5:
            reasons.append("cjk_denso_%.2f" % cjk_ratio)
        if not reasons:
            reasons.append("texto_novo")

        to_translate.append({
            "row": row,
            "key": key,
            "reasons": reasons,
        })

    return to_translate, skip, tm_hits


# ---------------------------------------------------------------------------
# Fluxo de traducao (engine injetavel para testes offline)
# ---------------------------------------------------------------------------


def warm_up_engine(engine):
    """Aquece o motor uma unica vez por processo, sem nunca levantar.

    Servidor local (Ollama) descarrega o modelo quando fica ocioso; a
    primeira requisicao paga o recarregamento e sozinha ja pode estourar o
    timeout, derrubando o inicio do lote. Este disparo curto move esse
    custo para fora do caminho critico. Engines de teste sem ``warm_up``
    sao ignorados. Devolve a mensagem de erro (str) ou ``None``.
    """
    warm_up = getattr(engine, "warm_up", None)
    if warm_up is None or getattr(engine, "_tdg_warmed_up", False):
        return None
    try:
        detail = warm_up()
    except Exception as exc:  # noqa: BLE001 - aquecimento e best-effort
        detail = _ascii(exc)
    engine._tdg_warmed_up = True
    return detail


def resolve_translations(keys, tm, engine, on_progress=None, repairs=None):
    """TM primeiro; so misses vao ao motor (modo resiliente quando suportado).

    ``on_progress(done, total)`` e chamado a medida que itens unicos ficam
    resolvidos: apos a consulta a TM e apos CADA chunk do motor (quando o
    engine suporta ``on_progress``), garantindo progresso incremental em
    vez de um unico estouro no final. Engines sem suporte ao kwarg sao
    chamados da forma antiga e recebem apenas uma linha de conclusao.

    ``repairs`` (dict opcional) recebe chave -> notas do reparo conservador
    de nomes (passo A1), aplicado SOMENTE a saidas do motor; hits de TM
    nunca sao alterados.

    Devolve ``(translations, tm_keys, engine_error, failed_keys)``:
    ``translations`` mapeia chave -> traducao, ``tm_keys`` e o conjunto de
    chaves vindas da memoria, ``engine_error`` guarda a mensagem quando o
    motor falhou POR INTEIRO e ``failed_keys`` mapeia chave -> nota curta
    dos itens que falharam individualmente no modo resiliente (divergencia
    de protocolo ou servidor indisponivel; os demais itens do mesmo lote
    prosseguem normalmente).
    """
    translations = {}
    tm_keys = set()
    engine_error = None
    failed_keys = {}
    if tm is not None:
        for key in keys:
            hit = tm.lookup(key)
            if isinstance(hit, tuple):
                # ChainedTM (cache global entre jogos): tupla (target,
                # indice da store que acertou); o alvo e o primeiro campo.
                hit = hit[0]
            if hit:
                translations[key] = hit
                tm_keys.add(key)
    if on_progress is not None and tm_keys:
        on_progress(len(tm_keys), len(keys))
    misses = [key for key in keys if key not in translations]
    if misses and engine is not None:
        warm_up_engine(engine)
        outputs = None
        reasons = {}
        resilient = getattr(engine, "translate_batch_resilient", None)
        if resilient is not None:
            try:
                call_kwargs = {}
                if _supports_on_progress(resilient) and on_progress is not None:
                    base_done = len(tm_keys)

                    def report(rel_done, rel_total):
                        on_progress(base_done + rel_done, len(keys))

                    call_kwargs["on_progress"] = report
                # Motivo por item falho (quando o engine suporta): distingue
                # divergencia de protocolo de servidor indisponivel, para o
                # CSV mostrar a causa real em vez de nota generica.
                if _accepts_kwarg(resilient, "collect_reasons"):
                    call_kwargs["collect_reasons"] = reasons
                outputs, failed_indices = resilient(misses, **call_kwargs)
            except TranslationError as exc:
                engine_error = _ascii(exc)
                outputs = None
        else:
            # Compatibilidade: engines antigos/fakes sem o metodo resiliente.
            try:
                outputs = engine.translate_batch(misses)
            except TranslationError as exc:
                engine_error = _ascii(exc)
                outputs = None
        if on_progress is not None:
            # Conclusao: garante o valor final mesmo sem callbacks por chunk.
            done = len(tm_keys) + (len(outputs) if outputs is not None else 0)
            on_progress(done, len(keys))
        if outputs is not None:
            if resilient is not None:
                failed_set = set(failed_indices or [])
                for index, key in enumerate(misses):
                    if index in failed_set:
                        failed_keys[key] = reasons.get(index) or RESILIENT_FAIL_NOTE
            for index, (key, target) in enumerate(zip(misses, outputs)):
                if key in failed_keys:
                    continue
                # Passo A1: reparo conservador SOMENTE na saida do motor;
                # hits de TM nunca passam por aqui. Notas ficam auditaveis.
                texto, notas = strip_spurious_brackets(key, target)
                translations[key] = texto
                if repairs is not None and notas:
                    repairs[key] = list(notas)
    return translations, tm_keys, engine_error, failed_keys


def build_records(rows, translations, tm_keys, failed_keys=None, repairs=None):
    """Associa cada row a sua traducao/origem (progresso ja foi emitido).

    ``repairs`` (dict opcional) traz chave -> notas do reparo de nomes do
    passo A1 (so saidas do motor); cada record ganha ``repair_notes``.
    """
    failed_keys = failed_keys or {}
    repairs = repairs or {}
    records = []
    for row in rows:
        key = row["text"].strip()
        translated = translations.get(key)
        if translated is None:
            origin = None
        elif key in tm_keys:
            origin = "tm"
        else:
            origin = "llm"
        records.append(
            {
                "row": row,
                "key": key,
                "translated": translated,
                "origin": origin,
                "fail_note": failed_keys.get(key),
                "repair_notes": list(repairs.get(key) or []),
            }
        )
    return records


def build_rows_by_file(records):
    """Agrupa rows por arquivo e marca a posicao da auditoria de cada row.

    ``apply_to_copy`` devolve auditorias agrupadas por arquivo, na ordem de
    insercao dos grupos; a marcacao permite casar cada auditoria com a sua
    row mesmo quando os arquivos se alternam na entrada.
    """
    grouped = {}
    members = {}
    for record in records:
        rel = str(record["row"]["file"]).replace("\\", "/")
        payload = dict(record["row"])
        payload["translated"] = record["translated"]
        grouped.setdefault(rel, []).append(payload)
        members.setdefault(rel, []).append(record)
    position = 0
    for rel in grouped:
        for _payload, record in zip(grouped[rel], members[rel]):
            record["_audit_index"] = position
            position += 1
    return grouped


def finalize_records(records, audits, engine_error):
    """Combina auditorias do applier com a origem da traducao por item."""
    total_audits = len(audits)
    for record in records:
        notes = []
        translated = record.get("translated")
        if translated is None:
            status = "failed"
            notes.append("sem traducao disponivel")
            if record.get("fail_note"):
                # Falha individual do modo resiliente: motivo curto do item.
                notes.append(record["fail_note"])
            elif engine_error:
                notes.append(engine_error)
        else:
            index = record.get("_audit_index")
            audit = audits[index] if isinstance(index, int) and index < total_audits else None
            if audit is None:
                status = "failed"
                notes.append("auditoria ausente do applier")
            else:
                notes.extend(audit.get("notes") or [])
                # Notas do reparo de nomes (passo A1): auditoria do que o
                # motor produziu e foi ajustado antes do applier.
                notes.extend(record.get("repair_notes") or [])
                applied_status = audit.get("status")
                if applied_status == "applied":
                    status = "tm_hit" if record.get("origin") == "tm" else "llm"
                elif applied_status == "needs_review":
                    status = "needs_review"
                else:
                    status = "failed"
        record["status"] = status
        record["notes"] = notes
    return records


def collect_new_pairs(records):
    pairs = []
    seen = set()
    for record in records:
        if record["status"] != "llm":
            continue
        key = record["key"]
        if key in seen:
            continue
        seen.add(key)
        pairs.append(
            {
                "source": key,
                "target": record["translated"],
                "file": str(record["row"]["file"]),
                "item_id": str(record["row"]["item_id"]),
            }
        )
    return pairs


def _line_number(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def write_csv_report(out_dir, records):
    csv_path = Path(out_dir) / REPORT_CSV
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for record in records:
            row = record["row"]
            writer.writerow(
                {
                    "item_id": str(row.get("item_id") or ""),
                    "status": record["status"],
                    "file": str(row.get("file") or ""),
                    "line": _line_number(row.get("line")),
                    "source_key": str(row.get("source_key") or ""),
                    "source": str(row.get("text") or ""),
                    "translated": record.get("translated") or "",
                    "notes": "; ".join(record.get("notes") or []),
                }
            )
    return csv_path


def write_md_report(out_dir, records, statuses, scan_path, src_root, created):
    md_path = Path(out_dir) / REPORT_MD
    lines = [
        "# Relatorio de traducao",
        "",
        "- Gerado em: %s" % created,
        "- Origem: %s" % scan_path,
        "- Raiz do jogo: %s" % src_root,
        "",
        "## Resumo por status",
        "",
    ]
    lines.extend("- %s: %d" % (name, statuses.get(name, 0)) for name in STATUS_ORDER)
    problems = [r for r in records if r["status"] in ("needs_review", "failed")]
    lines.extend(["", "## Itens para revisao ou falhos (%d)" % len(problems), ""])
    if not problems:
        lines.append("- Nenhum.")
    else:
        for record in problems:
            lines.append(
                "- %s | %s | linha %s | %s"
                % (
                    record["row"].get("item_id"),
                    record["row"].get("file"),
                    record["row"].get("line"),
                    "; ".join(record["notes"]) or "sem detalhes",
                )
            )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return md_path


# ---------------------------------------------------------------------------
# Subcomando retry: selecao de itens pelo relatorio existente
# ---------------------------------------------------------------------------


def select_ids_from_report(csv_path, statuses):
    """Le o relatorio CSV e devolve os item_ids com status no conjunto.

    Funcao pura: nenhum arquivo e alterado. O CSV e lido como utf-8-sig
    (mesmo padrao com que este CLI grava, incluindo BOM); a comparacao de
    status ignora caixa e espacos extras; item_id vazio e descartado.
    """
    wanted = {
        str(status).strip().lower() for status in statuses if str(status).strip()
    }
    selected = set()
    with open(csv_path, "r", newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            item_id = str(row.get("item_id") or "").strip()
            status = str(row.get("status") or "").strip().lower()
            if item_id and status in wanted:
                selected.add(item_id)
    return selected


def read_csv_ordered(csv_path):
    """Le o CSV e devolve ``(header, dict_item_id_para_row, list_item_id_order)``.

    Preserva a ordem de insercao (Python 3.7+ dicts sao ordered).
    Se houver item_id duplicado, a ultima ocorrencia vence.
    Cabecalho preservado exatamente como escrito no arquivo.
    """
    with open(csv_path, "r", newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or []
        rows_by_id = {}
        row_order = []
        for row in reader:
            item_id = str(row.get("item_id") or "").strip()
            if item_id:
                rows_by_id[item_id] = row
                if item_id not in row_order:
                    row_order.append(item_id)
    return header, rows_by_id, row_order


def merge_csv_after_retry(orig_by_id, orig_order, retried_csv_path, out_path):
    """Merge o CSV original (em memoria) com o resultado do retry e reescreve.

    ``orig_by_id`` e ``orig_order`` sao o CSV original ANTES de run_translate
    sobrescreve-lo. ``retried_csv_path`` e o CSV escrito pelo retry.
    Para cada item_id no resultado do retry:
    - Se o status mudou em relacao ao original, substitui a linha;
    - Se o item_id nao existia no original, adiciona.
    Mantem todas as linhas do original que NAO foram re-traduzidas.
    Ordena por (file, line) para consistencia.
    """
    _header_new, new_by_id, new_order = read_csv_ordered(retried_csv_path)

    merged = {}
    order = []
    for item_id in orig_order:
        merged[item_id] = orig_by_id[item_id]
        order.append(item_id)
    for item_id in new_order:
        if item_id not in merged:
            order.append(item_id)
        merged[item_id] = new_by_id[item_id]

    def _sort_key(item_id):
        row = merged[item_id]
        return (str(row.get("file") or ""), int(row.get("line") or 0))

    order.sort(key=_sort_key)

    header = list(CSV_FIELDS)
    with open(out_path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=header)
        writer.writeheader()
        for item_id in order:
            writer.writerow(merged[item_id])


def _parse_statuses(raw):
    """Converte 'failed,needs_review' em conjunto valido; invalido => CliError."""
    statuses = {
        part.strip().lower() for part in str(raw or "").split(",") if part.strip()
    }
    unknown = sorted(statuses - set(STATUS_ORDER))
    if unknown:
        raise CliError(
            "Status desconhecido(s): %s. Validos: %s."
            % (", ".join(unknown), ", ".join(STATUS_ORDER))
        )
    if not statuses:
        raise CliError("Nenhum status valido informado em --statuses.")
    return statuses


def _parse_item_ids(raw):
    """Converte 'A1,B2' em lista ordenada sem vazios nem duplicatas."""
    seen = set()
    result = []
    for part in str(raw or "").split(","):
        item_id = part.strip()
        if not item_id or item_id in seen:
            continue
        seen.add(item_id)
        result.append(item_id)
    return result


def validate_retry_item_ids(csv_path, item_ids):
    """Valida item_ids de retry contra o CSV e permite so failed/needs_review."""
    if not item_ids:
        raise CliError("Nenhum item_id valido informado para retry.")
    try:
        _header, rows_by_id, _order = read_csv_ordered(csv_path)
    except OSError:
        raise CliError(
            "Relatorio CSV nao encontrado: %s. Rode a traducao antes do retry."
            % csv_path
        )
    unknown = [item_id for item_id in item_ids if item_id not in rows_by_id]
    if unknown:
        raise CliError(
            "item_id(s) nao encontrado(s) no relatorio: %s."
            % ", ".join(unknown)
        )
    blocked = []
    for item_id in item_ids:
        status = str(rows_by_id[item_id].get("status") or "").strip().lower()
        if status not in ("failed", "needs_review"):
            blocked.append(item_id)
    if blocked:
        raise CliError(
            "item_id(s) nao pode ser reenviado porque o status nao e elegivel: %s."
            % ", ".join(blocked)
        )
    return list(item_ids)


def run_translate(
    scan_path,
    out_dir,
    tm_path=None,
    engine=None,
    dry_run=False,
    limit=None,
    tm_global_path=None,
    rows_override=None,
    events=None,
    tm_db_path=None,
):
    """Executa o fluxo completo de traducao. Engine e injetavel.

    ``tm_global_path`` (opcional) liga o cache global entre jogos: a
    consulta segue a cadeia [global, por-jogo] e os pares novos gravam
    nas DUAS memorias; na global o campo ``file`` sai prefixado com o id
    do jogo (nome da pasta de saida) para auditoria. Sem ele, o fluxo e
    identico ao anterior.

    ``rows_override`` (opcional, usado pelo subcomando retry): linhas ja
    filtradas do scan; quando fornecidas, substituem a carga do JSONL
    (``scan_path`` continua sendo a origem citada nos relatorios).
    """
    scan_path = Path(scan_path)
    out_dir = Path(out_dir)
    if not scan_path.is_file():
        raise CliError("Arquivo de scan nao encontrado: %s" % scan_path)

    if rows_override is None:
        rows, skipped = load_rows(scan_path)
    else:
        # Retry: linhas ja selecionadas pelo relatorio; nada e relido do
        # JSONL nem contado como ignorado. Copia rasa para nao aliasar
        # os dicts do chamador.
        rows = [dict(row) for row in rows_override]
        skipped = 0
    if limit is not None and limit > 0:
        rows = rows[:limit]
    total = len(rows)
    if total == 0:
        raise CliError("Nenhuma linha valida no arquivo de scan: %s" % scan_path)

    print("Linhas validas: %d | ignoradas: %d" % (total, skipped))

    src_root = derive_root(rows)
    if src_root is None or not src_root.is_dir():
        raise CliError("Raiz do jogo nao encontrada nas linhas do scan.")
    try:
        same = src_root.resolve() == out_dir.resolve()
    except OSError:
        same = False
    if same:
        raise CliError("A pasta de saida deve ser diferente da raiz do jogo.")

    game_tm = TMStore(tm_path) if tm_path else None
    global_tm = TMStore(tm_global_path) if tm_global_path else None
    sqlite_tm = (
        SQLiteTM(tm_db_path, rows, src_root)
        if tm_db_path and (not dry_run or Path(tm_db_path).is_file())
        else None
    )
    # Ordem fixa da cadeia quando ha as duas memorias: global primeiro,
    # TM por-jogo depois (primeiro acerto vence).
    stores = [
        store for store in (sqlite_tm, global_tm, game_tm) if store is not None
    ]
    if len(stores) > 1:
        tm = ChainedTM(stores)
    elif stores:
        tm = stores[0]
    else:
        tm = None
    keys = []
    seen = set()
    for row in rows:
        key = row["text"].strip()
        if key not in seen:
            seen.add(key)
            keys.append(key)

    # Progresso incremental para consumidores do stdout (painel Tk):
    # 0/N logo apos a carga/dedup, depois i/N a cada chunk resolvido.
    progress = _make_progress_printer(events)
    progress(0, len(keys))

    repairs = {}
    translations, tm_keys, engine_error, failed_keys = resolve_translations(
        keys, tm, engine, on_progress=progress, repairs=repairs
    )
    # Sinal agregado: se TODOS os itens novos falharam individualmente, o
    # problema e sistematico (servidor fora do ar, modelo errado ou resposta
    # sempre malformada) e precisa ficar visivel no log, nao escondida em
    # 940 linhas de CSV com a mesma nota.
    misses_total = sum(1 for key in keys if key not in translations)
    if misses_total and len(failed_keys) >= misses_total:
        print(
            "AVISO: o motor falhou para todos os %d itens novos; verifique "
            "URL/modelo/servidor de traducao." % misses_total
        )
    records = build_records(rows, translations, tm_keys, failed_keys, repairs)

    statuses = Counter()
    result = {
        "loaded": total,
        "skipped": skipped,
        "statuses": statuses,
        "csv_path": None,
        "md_path": None,
        "new_tm_pairs": [],
    }

    if dry_run:
        for record in records:
            if record["translated"] is None:
                record["status"] = "failed"
                notes = ["sem traducao disponivel"]
                if record.get("fail_note"):
                    notes.append(record["fail_note"])
                elif engine_error:
                    notes.append(engine_error)
                record["notes"] = notes
            else:
                record["status"] = "tm_hit" if record["origin"] == "tm" else "llm"
                record["notes"] = list(record.get("repair_notes") or [])
            statuses[record["status"]] += 1
        print("Resumo: " + _summary_line(statuses))
        print("dry-run: nada foi gravado em disco.")
        if sqlite_tm is not None:
            sqlite_tm.close()
        return result

    rows_by_file = build_rows_by_file(records)
    audits = appliers.apply_to_copy(rows_by_file, src_root, out_dir)
    finalize_records(records, audits, engine_error)
    for record in records:
        statuses[record["status"]] += 1

    out_dir.mkdir(parents=True, exist_ok=True)
    created = _now_iso()
    csv_path = write_csv_report(out_dir, records)
    md_path = write_md_report(out_dir, records, statuses, scan_path, src_root, created)

    new_pairs = collect_new_pairs(records)
    if new_pairs and game_tm is not None:
        game_tm.add_many(new_pairs)
    if new_pairs and global_tm is not None:
        # Cache global auditavel: campo file prefixado com o id do jogo
        # (nome da pasta de saida); a TM por-jogo guarda o caminho cru.
        game_id = str(out_dir.name or "").strip() or "jogo"
        global_tm.add_many(with_global_file_prefix(new_pairs, game_id))
    if new_pairs and sqlite_tm is not None:
        sqlite_tm.add_many(new_pairs)

    result.update(csv_path=csv_path, md_path=md_path, new_tm_pairs=new_pairs)
    print("Resumo: " + _summary_line(statuses))
    print("Relatorio CSV: %s" % csv_path)
    print("Relatorio MD: %s" % md_path)
    if game_tm is not None:
        print("Memoria de traducao: %s | novos pares: %d" % (tm_path, len(new_pairs)))
    if global_tm is not None:
        print("Memoria global: %s | novos pares: %d" % (tm_global_path, len(new_pairs)))
    if sqlite_tm is not None:
        sqlite_tm.close()
    return result


def _summary_line(statuses):
    return " ".join(
        "%s=%d" % (name, statuses.get(name, 0)) for name in STATUS_ORDER
    )


# ---------------------------------------------------------------------------
# Subcomandos protegidos: apply / restore (escrevem na arvore do JOGO)
# ---------------------------------------------------------------------------


def load_manifest(path):
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return doc if isinstance(doc, dict) else None


def _canonical_path(value):
    """Caminho ABSOLUTO canonico (resolve) para comparar e gravar.

    Aceita caminho relativo ou absoluto; caminho inexistente ainda vira
    absoluto normalizado ancorado no cwd. Nunca lanca para uso interno.
    """
    raw = str(value)
    try:
        return str(Path(raw).resolve())
    except OSError:
        return os.path.abspath(raw)


def _same_path(a, b):
    """Igualdade canonica de caminhos (resolve + normcase; Windows safe)."""
    if a is None or b is None:
        return False
    return os.path.normcase(_canonical_path(a)) == os.path.normcase(_canonical_path(b))


def normalize_manifest_entries(doc):
    """Normaliza e deduplica entradas do manifesto (migrador leve).

    Toda entrada com ``bak`` e regravada com caminho ABSOLUTO canonico.
    Entradas que apontam para o MESMO ``.bak`` fisico (formas relativas e
    absolutas misturadas) sao colapsadas em uma so, mantendo a de ``ts``
    mais recente (com ``file``/``sha256_before``/``ts`` da escolhida).
    Nao altera ``created`` nem o bloco ``restored`` (historico de
    auditoria). Retorna ``(entradas_normalizadas, houve_mudanca)``.
    """
    result = []
    by_key = {}
    changed = False
    for entry in doc.get("entries") or []:
        if not isinstance(entry, dict) or not entry.get("file"):
            changed = True  # entrada corrompida/sem arquivo: descartada
            continue
        bak_raw = str(entry.get("bak") or "")
        if not bak_raw:
            result.append(dict(entry))
            continue
        norm = dict(entry)
        norm["bak"] = _canonical_path(bak_raw)
        key = os.path.normcase(norm["bak"])
        idx = by_key.get(key)
        if idx is None:
            by_key[key] = len(result)
            result.append(norm)
            if norm != entry:
                changed = True
            continue
        changed = True  # duplicata canonica: manter somente a mais recente
        try:
            prev_ts = float(result[idx].get("ts") or 0.0)
            cur_ts = float(norm.get("ts") or 0.0)
        except (TypeError, ValueError):
            prev_ts, cur_ts = 0.0, -1.0
        if cur_ts >= prev_ts:
            result[idx] = norm
    return result, changed


MANIFEST_ENTRY_FIELDS = ("file", "bak", "sha256_before", "ts")


def _merge_manifest_entries(old_entries, plan, finalize=False):
    """Funde o estado da aplicacao atual nas entradas do manifesto.

    ``bak``/``sha256_before``/``ts`` originais nunca mudam: o ``.bak`` e a
    referencia do ``restore``. O que se acrescenta e ``sha256_after``, o
    hash do conteudo que NOS gravamos por ultimo, que e o que permite
    reaplicar por cima do proprio resultado.

    Com ``finalize=False`` (escrita do manifesto antes do jogo) um
    ``sha256_after`` existente e preservado, porque o disco ainda esta
    nele. Com ``finalize=True`` (depois do jogo) o hash vira o novo
    estado, e e REMOVIDO dos arquivos cuja gravacao falhou -- assim a
    proxima aplicacao ve o jogo diferente e aborta em vez de sobrescrever.
    """
    merged = [dict(entry) for entry in old_entries]
    index_by_file = {}
    for index, entry in enumerate(merged):
        index_by_file.setdefault(str(entry.get("file")), index)

    for entry in plan:
        fields = {key: entry[key] for key in MANIFEST_ENTRY_FIELDS if key in entry}
        after = str(entry.get("_sha256_after") or "")
        index = index_by_file.get(str(entry["file"])) if entry.get("_registered") else None
        if index is not None:
            updated = dict(merged[index])
            updated.update(fields)
            if after:
                updated["sha256_after"] = after
            elif finalize:
                updated.pop("sha256_after", None)
            merged[index] = updated
            continue
        if after:
            fields["sha256_after"] = after
        merged.append(fields)
    return merged


def _approved_snapshot_candidates(translated_dir, manifest_path, manifest_sha256):
    """Carrega uma lista fechada de arquivos e preserva os bytes verificados.

    A lista e o hash chegam do backend Rust. Todos os bytes sao lidos e
    conferidos antes de qualquer escrita no jogo; o apply usa estes mesmos
    bytes em memoria, sem reabrir caminhos mutaveis depois da validacao.
    """
    expected_manifest_hash = str(manifest_sha256 or "")
    if len(expected_manifest_hash) != 64 or any(
        char not in "0123456789abcdef" for char in expected_manifest_hash
    ):
        raise CliError("Hash do snapshot aprovado e invalido.")
    try:
        manifest_bytes = Path(manifest_path).read_bytes()
    except OSError as exc:
        raise CliError(
            "Manifesto do snapshot aprovado nao pode ser lido: %s" % _ascii(exc)
        )
    if hashlib.sha256(manifest_bytes).hexdigest() != expected_manifest_hash:
        raise CliError("Manifesto do snapshot aprovado foi alterado.")
    try:
        manifest = json.loads(manifest_bytes.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise CliError(
            "Manifesto do snapshot aprovado e invalido: %s" % _ascii(exc)
        )
    if (
        not isinstance(manifest, dict)
        or set(manifest) != {"schemaVersion", "files"}
        or manifest.get("schemaVersion") != 1
        or not isinstance(manifest.get("files"), list)
    ):
        raise CliError("Manifesto do snapshot aprovado possui schema invalido.")

    expected = {}
    for entry in manifest["files"]:
        if not isinstance(entry, dict) or set(entry) != {"relativePath", "sha256"}:
            raise CliError("Manifesto do snapshot aprovado possui entrada invalida.")
        rel = entry.get("relativePath")
        sha256 = entry.get("sha256")
        if not isinstance(rel, str) or not isinstance(sha256, str):
            raise CliError("Manifesto do snapshot aprovado possui entrada invalida.")
        parts = rel.split("/")
        if (
            not rel
            or "\\" in rel
            or any(part in ("", ".", "..") for part in parts)
            or ":" in parts[0]
            or len(sha256) != 64
            or any(char not in "0123456789abcdef" for char in sha256)
            or rel in expected
        ):
            raise CliError("Manifesto do snapshot aprovado possui entrada invalida.")
        expected[rel] = sha256

    root = Path(translated_dir).resolve()
    actual = {}
    try:
        for path in sorted(root.rglob("*")):
            is_junction = getattr(path, "is_junction", lambda: False)
            if path.is_symlink() or is_junction():
                raise CliError("Snapshot aprovado contem link ou junction.")
            if path.is_dir():
                continue
            if not path.is_file():
                raise CliError("Snapshot aprovado contem entrada que nao e arquivo.")
            rel = path.relative_to(root).as_posix()
            # O manifesto vem do Rust, que descarta os relatorios por NOME
            # de arquivo em qualquer profundidade. A comparacao aqui e por
            # conjunto exato, entao ela precisa descartar os mesmos nomes:
            # a pasta traduzida real sempre guarda translation_report.csv e
            # .md ao lado das copias, e conta-los como "extras" derrubava
            # todo apply antes de escrever qualquer coisa.
            if path.name in NON_GAME_FILES:
                continue
            if rel in actual:
                raise CliError("Snapshot aprovado contem caminho duplicado.")
            actual[rel] = path.read_bytes()
    except OSError as exc:
        raise CliError("Snapshot aprovado nao pode ser lido: %s" % _ascii(exc))

    if set(actual) != set(expected):
        raise CliError("Snapshot aprovado possui arquivos extras ou ausentes.")
    for rel, data in actual.items():
        if hashlib.sha256(data).hexdigest() != expected[rel]:
            raise CliError("Snapshot aprovado possui arquivo alterado: %s" % rel)
    return [
        (rel, root.joinpath(*rel.split("/")), actual[rel]) for rel in sorted(actual)
    ]


def cmd_apply(
    translated_dir,
    game_root,
    approve,
    return_result=False,
    approved_snapshot_manifest=None,
    approved_snapshot_hash=None,
    artifact_callback=None,
):
    """Copia traduzidos sobre o jogo com backup .bak e manifesto.

    Sem aprovacao: nenhuma escrita, exit 3.

    Idempotente: se o arquivo ja possui ``.bak`` e o conteudo atual do jogo
    continua identico a um estado nosso (o ``sha256_after`` da ultima aplicacao,
    ou o ``sha256_before`` registrado no manifesto quando nada foi aplicado
    ainda; na falta de registro, o hash do proprio ``.bak``), o apply REAPLICA
    a copia traduzida MANTENDO o ``.bak`` original byte-identico (nao regenera
    backup nem duplica entrada no manifesto). Isso permite refazer rodadas de
    traducao seguidas sem remover backup. Se o arquivo do jogo mudou para fora
    dos dois estados acima (modificacao externa), aquele arquivo e ABORTADO com
    nota clara e nada e escrito nele.

    Codigos de saida: 0 ok | 2 entrada invalida ou falha de gravacao |
    3 sem aprovacao | 4 nada aplicado (arquivo(s) protegido(s)).
    """
    if not approve:
        print("ERRO: escrita nos arquivos do jogo exige --i-approve-write-game-files.")
        print("Nada foi gravado.")
        return _legacy_or_result(
            CommandResult(
                3, {}, [], "A aprovacao para escrita no jogo e obrigatoria."
            ),
            return_result,
        )

    translated_dir = Path(translated_dir)
    game_root = Path(game_root)
    if not translated_dir.is_dir():
        print("ERRO: pasta traduzida nao encontrada: %s" % translated_dir)
        return _legacy_or_result(
            CommandResult(2, {}, [], "Pasta traduzida nao encontrada."),
            return_result,
        )
    if not game_root.is_dir():
        print("ERRO: raiz do jogo nao encontrada: %s" % game_root)
        return _legacy_or_result(
            CommandResult(2, {}, [], "Raiz do jogo nao encontrada."), return_result
        )

    if bool(approved_snapshot_manifest) != bool(approved_snapshot_hash):
        print("ERRO: manifesto e hash do snapshot aprovado devem ser informados juntos.")
        print("Nada foi gravado.")
        return _legacy_or_result(
            CommandResult(2, {}, [], "Snapshot aprovado incompleto."), return_result
        )

    if approved_snapshot_manifest:
        try:
            candidates = _approved_snapshot_candidates(
                translated_dir,
                approved_snapshot_manifest,
                approved_snapshot_hash,
            )
        except CliError as exc:
            print("ERRO: %s" % exc)
            print("Nada foi gravado.")
            return _legacy_or_result(
                CommandResult(exc.exit_code, {}, [], str(exc)), return_result
            )
    else:
        candidates = []
        for path in sorted(translated_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(translated_dir).as_posix()
            parts = rel.split("/")
            # Relatorios e manifesto sao descartados por NOME em qualquer
            # profundidade, como o backend Rust faz. Comparar pelo caminho
            # exato so pegaria a raiz da pasta de saida, e um relatorio
            # aninhado viraria "payload" do jogo.
            if path.name in NON_GAME_FILES or rel.endswith(".tmp"):
                continue
            # Pastas de trabalho do pipeline (chunks, prompts, controles dos
            # workers) moram ao lado da copia traduzida e nunca devem entrar
            # no jogo. Sem isto o apply copiava os .jsonl de chunk para dentro
            # da arvore do jogo.
            if any(part in NON_GAME_DIRS for part in parts[:-1]):
                continue
            candidates.append((rel, path, None))

    manifest_path = translated_dir / MANIFEST_NAME
    old_doc = load_manifest(manifest_path)
    old_total = 0
    old_entries = []
    migrated = False
    if old_doc is not None:
        manifest_root = str(old_doc.get("game_root") or "")
        if manifest_root and not _same_path(manifest_root, game_root):
            print(
                "ERRO: manifesto pertence a outra raiz de jogo: %s"
                % manifest_root
            )
            print("Nada foi gravado.")
            return _legacy_or_result(
                CommandResult(2, {}, [], "Manifesto pertence a outra raiz de jogo."),
                return_result,
            )
        # Migrador leve: manifesto antigo com entradas relativas/absolutas
        # duplicadas e normalizado+dedupado na carga; ``created`` e o bloco
        # ``restored`` permanecem intactos (o regravamento acontece junto da
        # escrita unica do manifesto, antes de qualquer escrita no jogo).
        old_total = len(old_doc.get("entries") or [])
        old_entries, migrated = normalize_manifest_entries(old_doc)
        if migrated:
            print(
                "Nota: manifesto anterior regravado normalizado/deduplicado"
                " (%d -> %d entradas)." % (old_total, len(old_entries))
            )
    registered_by_file = {}
    for entry in old_entries:
        registered_by_file[str(entry.get("file"))] = entry

    plan = []       # tudo que sera escrito (backup novo ou reaproveitado)
    protected = []  # (rel, motivo): jogo mudou desde o backup; nao escrever
    missing = []
    for rel, source_path, approved_bytes in candidates:
        original = _safe_game_path(game_root, rel)
        if original is None or not original.is_file():
            missing.append(rel)
            continue
        bak = Path(str(original) + ".bak")
        if not bak.exists():
            plan.append(
                {
                    "file": rel,
                    "bak": _canonical_path(bak),
                    "sha256_before": sha256_of(original),
                    "ts": time.time(),
                    "_orig": original,
                    "_src": source_path,
                    "_approved_bytes": approved_bytes,
                    "_keep_bak": False,
                    "_registered": False,
                }
            )
            continue
        # .bak ja existe: reaplicar so se o jogo ainda estiver em um estado
        # que NOSEHAMOS o direito de sobrescrever. Ha dois estados validos:
        # ``sha256_before`` (ainda nao aplicamos nada) e ``sha256_after`` da
        # ultima aplicacao nossa (ja aplicamos e podemos refazer). Qualquer
        # outro conteudo significa que o jogo mudou por fora e aborta.
        current_hash = sha256_of(original)
        registered = registered_by_file.get(rel)
        trusted_hash = None
        last_applied = None
        if registered is not None and _same_path(registered.get("bak"), str(bak)):
            # Comparacao canonica: manifesto antigo pode ter gravado o .bak
            # em forma relativa ou absoluta; o arquivo fisico e o mesmo.
            trusted_hash = str(registered.get("sha256_before") or "") or None
            last_applied = str(registered.get("sha256_after") or "") or None
        reference_hash = trusted_hash
        if reference_hash is None:
            # .bak orfao (manifesto ausente/perdido): o proprio .bak define
            # o estado original conhecido.
            try:
                reference_hash = sha256_of(bak)
            except OSError:
                reference_hash = None
        already_applied = last_applied is not None and current_hash == last_applied
        if reference_hash is None or (
            current_hash != reference_hash and not already_applied
        ):
            protected.append(
                (
                    rel,
                    "jogo mudou desde o backup; .bak preservado",
                )
            )
            continue
        plan.append(
            {
                "file": rel,
                "bak": _canonical_path(bak),
                "sha256_before": reference_hash,
                "ts": (
                    float(registered.get("ts"))
                    if trusted_hash is not None and registered.get("ts")
                    else time.time()
                ),
                "_orig": original,
                "_src": source_path,
                "_approved_bytes": approved_bytes,
                "_keep_bak": True,
                # Entrada ja registrada no manifesto nao pode duplicar;
                # orfaos ganham registro novo com o hash do proprio .bak.
                "_registered": trusted_hash is not None,
            }
        )

    doc = old_doc or {"created": _now_iso(), "entries": []}
    doc["game_root"] = _canonical_path(game_root)
    doc["entries"] = _merge_manifest_entries(old_entries, plan)
    # Manifesto gravado ANTES da primeira escrita no jogo.
    _atomic_write_text(
        manifest_path, json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
    )
    recovery_artifacts = [("appliedManifest", manifest_path)]
    if artifact_callback is not None:
        artifact_callback("appliedManifest", manifest_path)

    written = 0
    reused = 0
    failures = []
    for entry in plan:
        original = entry["_orig"]
        bak = Path(entry["bak"])
        if entry["_keep_bak"]:
            # Reaplicacao idempotente: o .bak original permanece intocado;
            # apenas confirma que segue legivel antes de sobrescrever o jogo.
            reused += 1
            try:
                bak.read_bytes()
            except OSError as exc:
                failures.append((entry["file"], _ascii(exc)))
                continue
        else:
            data = original.read_bytes()
            try:
                bak.write_bytes(data)
                if bak.read_bytes() != data:
                    raise OSError("backup divergente apos gravar")
            except OSError as exc:
                failures.append((entry["file"], _ascii(exc)))
                continue
        try:
            source_bytes = entry["_approved_bytes"]
            if source_bytes is None:
                source_bytes = entry["_src"].read_bytes()
            original.write_bytes(source_bytes)
        except OSError as exc:
            failures.append((entry["file"], _ascii(exc)))
            continue
        written += 1
        # Estado que NOS gravamos: e o que autoriza a reaplicar por cima.
        entry["_sha256_after"] = hashlib.sha256(source_bytes).hexdigest()

    if any(entry.get("_sha256_after") for entry in plan):
        doc["entries"] = _merge_manifest_entries(old_entries, plan, finalize=True)
        _atomic_write_text(
            manifest_path, json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
        )

    print(
        "Aplicados: %d | backup reaproveitado: %d | protegidos (jogo mudou): %d"
        " | sem original: %d"
        % (written, reused, len(protected), len(missing))
    )
    for entry in plan:
        if entry["_keep_bak"]:
            print("  reaplicado, backup original mantido: %s" % entry["file"])
    for rel, motivo in protected:
        print("  abortado, %s: %s" % (motivo, rel))
    for rel in missing:
        print("  ignorado, original ausente no jogo: %s" % rel)
    for rel, detail in failures:
        print("  falha ao gravar: %s (%s)" % (rel, detail))

    counts = {
        "applied": written,
        "reusedBackups": reused,
        "protected": len(protected),
        "missingOriginal": len(missing),
        "failures": len(failures),
    }
    if failures:
        return _legacy_or_result(
            CommandResult(
                2,
                counts,
                recovery_artifacts,
                "Falha ao aplicar um ou mais arquivos.",
            ),
            return_result,
        )
    if written == 0 and protected:
        return _legacy_or_result(
            CommandResult(
                4,
                counts,
                recovery_artifacts,
                "Nenhum arquivo foi aplicado por protecao do jogo.",
            ),
            return_result,
        )
    return _legacy_or_result(
        CommandResult(0, counts, recovery_artifacts), return_result
    )


def _validated_restore_plan(doc):
    """Resolve e sela todos os backups em memoria antes de qualquer escrita."""
    entries = doc.get("entries") or []
    game_root_raw = str(doc.get("game_root") or "")
    if not game_root_raw or not isinstance(entries, list) or not entries:
        raise CliError("Manifesto de restore nao possui raiz e entradas validas.")
    game_root = Path(game_root_raw).resolve()
    if not game_root.is_dir():
        raise CliError("A raiz registrada no manifesto nao esta disponivel.")

    plan = []
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise CliError("Manifesto de restore possui entrada invalida.")
        rel = str(entry.get("file") or "").replace("\\", "/")
        expected = str(entry.get("sha256_before") or "")
        original = _safe_game_path(game_root, rel)
        if (
            original is None
            or rel in seen
            or len(expected) != 64
            or any(char not in "0123456789abcdef" for char in expected)
        ):
            raise CliError("Entrada de restore invalida: %s" % (rel or "(sem arquivo)"))
        seen.add(rel)

        expected_backup = Path(str(original) + ".bak").resolve()
        backup_raw = str(entry.get("bak") or "")
        try:
            backup = Path(backup_raw).resolve()
        except OSError:
            backup = Path(backup_raw)
        if not backup_raw or backup != expected_backup or not backup.is_file():
            raise CliError("Backup ausente ou fora do destino registrado: %s" % rel)
        try:
            data = backup.read_bytes()
        except OSError as exc:
            raise CliError("Backup nao pode ser lido: %s (%s)" % (rel, _ascii(exc)))
        if hashlib.sha256(data).hexdigest() != expected:
            raise CliError("Hash do backup nao confere: %s" % rel)
        plan.append(
            {
                "file": rel,
                "original": original,
                "backup": backup,
                "expected": expected,
                "data": data,
            }
        )
    return plan


def _approved_restore_plan(manifest_path, snapshot_manifest_path, snapshot_hash):
    """Valida a autoridade Rust e carrega todos os backups congelados em memoria."""
    expected_snapshot_hash = str(snapshot_hash or "")
    if len(expected_snapshot_hash) != 64 or any(
        char not in "0123456789abcdef" for char in expected_snapshot_hash
    ):
        raise CliError("Hash do snapshot de restore e invalido.")
    snapshot_manifest_path = Path(snapshot_manifest_path)
    try:
        snapshot_bytes = snapshot_manifest_path.read_bytes()
    except OSError as exc:
        raise CliError("Snapshot de restore nao pode ser lido: %s" % _ascii(exc))
    if hashlib.sha256(snapshot_bytes).hexdigest() != expected_snapshot_hash:
        raise CliError("Manifesto do snapshot de restore foi alterado.")
    try:
        snapshot_doc = json.loads(snapshot_bytes.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise CliError("Snapshot de restore e invalido: %s" % _ascii(exc))
    if (
        not isinstance(snapshot_doc, dict)
        or set(snapshot_doc)
        != {"schemaVersion", "sourceManifestSha256", "gameRoot", "files"}
        or snapshot_doc.get("schemaVersion") != 1
        or not isinstance(snapshot_doc.get("files"), list)
    ):
        raise CliError("Snapshot de restore possui schema invalido.")

    source_hash = str(snapshot_doc.get("sourceManifestSha256") or "")
    if len(source_hash) != 64 or any(
        char not in "0123456789abcdef" for char in source_hash
    ):
        raise CliError("Hash do manifesto de auditoria e invalido.")
    try:
        source_bytes = Path(manifest_path).read_bytes()
    except OSError as exc:
        raise CliError("Manifesto de auditoria nao pode ser lido: %s" % _ascii(exc))
    if hashlib.sha256(source_bytes).hexdigest() != source_hash:
        raise CliError("Manifesto de auditoria mudou depois da confirmacao.")
    try:
        source_doc = json.loads(source_bytes.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise CliError("Manifesto de auditoria e invalido: %s" % _ascii(exc))
    if not isinstance(source_doc, dict):
        raise CliError("Manifesto de auditoria e invalido.")

    filename = snapshot_manifest_path.name
    suffix = ".manifest.json"
    if not filename.endswith(suffix) or len(filename) == len(suffix):
        raise CliError("Caminho do snapshot de restore e invalido.")
    snapshot_root = snapshot_manifest_path.parent / filename[: -len(suffix)]
    snapshot_root = snapshot_root.resolve()
    if not snapshot_root.is_dir():
        raise CliError("Pasta do snapshot de restore nao esta disponivel.")

    game_root = Path(str(snapshot_doc.get("gameRoot") or "")).resolve()
    if not game_root.is_dir() or not _same_path(source_doc.get("game_root"), game_root):
        raise CliError("Destino do snapshot de restore nao confere.")
    source_entries = source_doc.get("entries") or []
    if not isinstance(source_entries, list):
        raise CliError("Manifesto de auditoria nao possui entradas validas.")
    source_by_file = {
        str(entry.get("file") or "").replace("\\", "/"): entry
        for entry in source_entries
        if isinstance(entry, dict)
    }

    expected_files = {}
    plan = []
    for entry in snapshot_doc["files"]:
        if (
            not isinstance(entry, dict)
            or set(entry) != {"relativePath", "backupRelativePath", "sha256"}
        ):
            raise CliError("Snapshot de restore possui entrada invalida.")
        rel = entry.get("relativePath")
        backup_rel = entry.get("backupRelativePath")
        expected = entry.get("sha256")
        if not all(isinstance(value, str) for value in (rel, backup_rel, expected)):
            raise CliError("Snapshot de restore possui entrada invalida.")
        rel_parts = rel.split("/")
        backup_parts = backup_rel.split("/")
        original = _safe_game_path(game_root, rel)
        source_entry = source_by_file.get(rel)
        if (
            original is None
            or "\\" in rel
            or "\\" in backup_rel
            or any(part in ("", ".", "..") for part in rel_parts)
            or any(part in ("", ".", "..") for part in backup_parts)
            or backup_parts[0] != "backups"
            or len(expected) != 64
            or any(char not in "0123456789abcdef" for char in expected)
            or rel in expected_files
            or not isinstance(source_entry, dict)
            or source_entry.get("sha256_before") != expected
        ):
            raise CliError("Snapshot de restore possui entrada invalida: %s" % (rel or "(sem arquivo)"))
        backup = snapshot_root.joinpath(*backup_parts)
        try:
            backup_canonical = backup.resolve()
            backup_canonical.relative_to(snapshot_root)
        except (OSError, ValueError):
            raise CliError("Backup congelado saiu do snapshot: %s" % rel)
        if not backup_canonical.is_file():
            raise CliError("Backup congelado esta ausente: %s" % rel)
        expected_files[backup_rel] = (rel, original, backup_canonical, expected)

    actual_files = {}
    try:
        for path in sorted(snapshot_root.rglob("*")):
            is_junction = getattr(path, "is_junction", lambda: False)
            if path.is_symlink() or is_junction():
                raise CliError("Snapshot de restore contem link ou junction.")
            if path.is_dir():
                continue
            if not path.is_file():
                raise CliError("Snapshot de restore contem entrada invalida.")
            actual_files[path.relative_to(snapshot_root).as_posix()] = path
    except OSError as exc:
        raise CliError("Snapshot de restore nao pode ser enumerado: %s" % _ascii(exc))
    if set(actual_files) != set(expected_files):
        raise CliError("Snapshot de restore possui arquivos extras ou ausentes.")

    for backup_rel in sorted(actual_files):
        rel, original, backup, expected = expected_files[backup_rel]
        try:
            data = backup.read_bytes()
        except OSError as exc:
            raise CliError("Backup congelado nao pode ser lido: %s (%s)" % (rel, _ascii(exc)))
        if hashlib.sha256(data).hexdigest() != expected:
            raise CliError("Hash do backup congelado nao confere: %s" % rel)
        plan.append(
            {
                "file": rel,
                "original": original,
                "backup": backup,
                "expected": expected,
                "data": data,
            }
        )
    if set(source_by_file) != {entry["file"] for entry in plan}:
        raise CliError("Snapshot de restore nao cobre todo o manifesto de auditoria.")
    return source_doc, plan


def cmd_restore(
    manifest_path,
    return_result=False,
    approved_snapshot_manifest=None,
    approved_snapshot_hash=None,
    artifact_callback=None,
):
    """Restaura somente depois de validar e selar todos os backups em memoria."""
    manifest_path = Path(manifest_path)
    if not manifest_path.is_file():
        print("ERRO: manifesto nao encontrado: %s" % manifest_path)
        return _legacy_or_result(
            CommandResult(2, {}, [], "Manifesto nao encontrado."), return_result
        )
    if bool(approved_snapshot_manifest) != bool(approved_snapshot_hash):
        print("ERRO: manifesto e hash do snapshot de restore devem ser informados juntos.")
        print("Nada foi gravado.")
        return _legacy_or_result(
            CommandResult(2, {}, [], "Snapshot de restore incompleto."), return_result
        )

    try:
        if approved_snapshot_manifest:
            doc, plan = _approved_restore_plan(
                manifest_path,
                approved_snapshot_manifest,
                approved_snapshot_hash,
            )
        else:
            doc = load_manifest(manifest_path)
            if doc is None:
                raise CliError("Manifesto invalido.")
            plan = _validated_restore_plan(doc)
    except CliError as exc:
        print("ERRO: %s" % exc)
        print("Nada foi gravado.")
        return _legacy_or_result(
            CommandResult(exc.exit_code, {}, [], str(exc)), return_result
        )

    if artifact_callback is not None:
        artifact_callback("restoreManifest", manifest_path)
    restored = []
    ok_count = 0
    failures = 0
    for entry in plan:
        rel = entry["file"]
        expected = entry["expected"]
        record = {"file": rel}
        original = entry["original"]
        try:
            original.parent.mkdir(parents=True, exist_ok=True)
            original.write_bytes(entry["data"])
        except OSError as exc:
            record["ok"] = False
            record["motivo"] = _ascii(exc)
            failures += 1
        else:
            actual = hashlib.sha256(entry["data"]).hexdigest()
            record["sha256_after"] = actual
            record["ok"] = actual == expected
            if record["ok"]:
                ok_count += 1
            else:
                failures += 1
        restored.append(record)

    # APPEND da lista ``restored`` no mesmo manifesto (backups preservados).
    doc["restored"] = restored
    _atomic_write_text(
        manifest_path, json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
    )
    print("Restaurados: %d | falhas: %d" % (ok_count, failures))
    result = CommandResult(
        0 if failures == 0 else 2,
        {"restored": ok_count, "failures": failures},
        [("restoreManifest", manifest_path)],
        None if failures == 0 else "Falha ao restaurar um ou mais arquivos.",
    )
    return _legacy_or_result(result, return_result)


# ---------------------------------------------------------------------------
# Interface de linha de comando
# ---------------------------------------------------------------------------


# Custo de geracao cresce com o tamanho do chunk: um timeout fixo curto
# derruba lotes legitimos (10 falas longas de JP medidas em ~33s num 7B
# local) e, no modo resiliente, cada estouro ainda se subdivide e re-tenta,
# cascateando a falha pelo lote inteiro. O teto evita espera infinita.
ENGINE_TIMEOUT_BASE_SECONDS = 30
ENGINE_TIMEOUT_PER_ITEM_SECONDS = 15
ENGINE_TIMEOUT_MAX_SECONDS = 300
ENGINE_RETRIES = 2


def engine_timeout_seconds(chunk_size):
    """Timeout por requisicao proporcional ao numero de textos do chunk."""
    estimated = ENGINE_TIMEOUT_BASE_SECONDS + ENGINE_TIMEOUT_PER_ITEM_SECONDS * max(
        1, int(chunk_size)
    )
    return min(estimated, ENGINE_TIMEOUT_MAX_SECONDS)


def _build_engine(chunk_size, engine_url, engine_model):
    """Valida --chunk-size e constroi o motor; entrada invalida => CliError."""
    if not MIN_CHUNK_SIZE <= chunk_size <= MAX_CHUNK_SIZE:
        raise CliError(
            "--chunk-size deve estar entre %d e %d (recebido %d)."
            % (MIN_CHUNK_SIZE, MAX_CHUNK_SIZE, chunk_size)
        )
    return OpenAICompatEngine(
        base_url=engine_url or DEFAULT_ENGINE_URL,
        model=engine_model or DEFAULT_ENGINE_MODEL,
        timeout=engine_timeout_seconds(chunk_size),
        retries=ENGINE_RETRIES,
        chunk_size=chunk_size,
    )


def cmd_translate_cli(argv):
    parser = argparse.ArgumentParser(
        prog="python -m tradutordgames.pipeline",
        description="Traduz textos de um scan JSONL gerando copias seguras e relatorios.",
    )
    parser.add_argument("scan", help="Arquivo JSONL produzido pelo extrator.")
    parser.add_argument(
        "--out-dir",
        required=True,
        help="Pasta de saida das copias traduzidas (unica area escrita).",
    )
    parser.add_argument(
        "--tm", default=None, help="Arquivo JSONL da memoria de traducao (opcional)."
    )
    parser.add_argument(
        "--tm-global",
        default=None,
        help=(
            "Arquivo JSONL do cache global entre jogos (consultado ANTES da "
            "TM por-jogo; pares novos gravam nas duas memorias)."
        ),
    )
    parser.add_argument(
        "--tm-db",
        default=None,
        help="Indice SQLite persistente (path explicito fornecido pelo host).",
    )
    parser.add_argument(
        "--engine-url",
        default=None,
        help="URL base compativel com OpenAI (padrao Ollama local).",
    )
    parser.add_argument(
        "--engine-model", default=None, help="Modelo usado pelo motor de traducao."
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=DEFAULT_CHUNK_SIZE,
        help=(
            "Textos por requisicao ao motor (de %d a %d; padrao %d)."
            % (MIN_CHUNK_SIZE, MAX_CHUNK_SIZE, DEFAULT_CHUNK_SIZE)
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Nao grava nada em disco; apenas mostra o resultado.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Processa apenas os N primeiros itens validos.",
    )
    add_events_jsonl_argument(parser)
    args = parser.parse_args(argv)
    events = writer_from_args(args)

    try:
        engine = _build_engine(args.chunk_size, args.engine_url, args.engine_model)
    except CliError as exc:
        print("ERRO: %s" % exc)
        events.emit("error", message=str(exc), exitCode=exc.exit_code)
        return exc.exit_code
    try:
        result = run_translate(
            scan_path=args.scan,
            out_dir=args.out_dir,
            tm_path=args.tm,
            engine=engine,
            dry_run=args.dry_run,
            limit=args.limit,
            tm_global_path=args.tm_global,
            events=events,
            tm_db_path=args.tm_db,
        )
    except CliError as exc:
        print("ERRO: %s" % exc)
        events.emit("error", message=str(exc), exitCode=exc.exit_code)
        return exc.exit_code
    if result["csv_path"] is not None:
        events.emit("artifact", kind="translationCsv", path=str(result["csv_path"]))
    if result["md_path"] is not None:
        events.emit("artifact", kind="translationReport", path=str(result["md_path"]))
    events.emit("summary", outcome="succeeded", counts=dict(result["statuses"]))
    return 0


def cmd_apply_cli(argv):
    parser = argparse.ArgumentParser(
        prog="python -m tradutordgames.pipeline apply",
        description=(
            "Copia os arquivos traduzidos por cima do jogo, criando backup "
            ".bak byte-identico e applied_manifest.json."
        ),
    )
    parser.add_argument(
        "--translated-dir", required=True, help="Pasta com os arquivos traduzidos."
    )
    parser.add_argument(
        "--game-root", required=True, help="Raiz do jogo que recebera as traducoes."
    )
    parser.add_argument(
        "--approved-snapshot-manifest",
        default=None,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--approved-snapshot-hash",
        default=None,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--i-approve-write-game-files",
        action="store_true",
        help="Aprovacao obrigatoria para escrever nos arquivos do jogo.",
    )
    add_events_jsonl_argument(parser)
    args = parser.parse_args(argv)
    events = writer_from_args(args)
    result = cmd_apply(
        args.translated_dir,
        args.game_root,
        args.i_approve_write_game_files,
        return_result=True,
        approved_snapshot_manifest=args.approved_snapshot_manifest,
        approved_snapshot_hash=args.approved_snapshot_hash,
        artifact_callback=lambda kind, path: events.emit(
            "artifact", kind=kind, path=str(path)
        ),
    )
    _emit_command_result(events, result, emit_artifacts=False)
    return result.exit_code


def cmd_restore_cli(argv):
    parser = argparse.ArgumentParser(
        prog="python -m tradutordgames.pipeline restore",
        description="Restaura os originais do jogo a partir dos .bak do manifesto.",
    )
    parser.add_argument(
        "--manifest", required=True, help="Caminho do applied_manifest.json."
    )
    parser.add_argument(
        "--approved-snapshot-manifest",
        default=None,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--approved-snapshot-hash",
        default=None,
        help=argparse.SUPPRESS,
    )
    add_events_jsonl_argument(parser)
    args = parser.parse_args(argv)
    events = writer_from_args(args)
    result = cmd_restore(
        args.manifest,
        return_result=True,
        approved_snapshot_manifest=args.approved_snapshot_manifest,
        approved_snapshot_hash=args.approved_snapshot_hash,
        artifact_callback=lambda kind, path: events.emit(
            "artifact", kind=kind, path=str(path)
        ),
    )
    _emit_command_result(events, result, emit_artifacts=False)
    return result.exit_code


def cmd_retry(
    args,
    engine,
    statuses=None,
    selected_item_ids=None,
    events=None,
    return_result=False,
):
    """Re-traduz apenas os itens selecionados do relatorio existente.

    Le o ``translation_report.csv`` da pasta de saida, filtra as linhas
    do scan pelos item_ids com status escolhido e roda ``run_translate``
    com esse subconjunto; CSV/MD sao regravados normalmente ao final.
    Com ``--force-engine`` toda memoria de traducao e bypassada; sem ele
    vale a cadeia normal (global antes da por-jogo).
    """
    if statuses is None:
        statuses = _parse_statuses(args.statuses)
    out_dir = Path(args.out_dir)
    csv_path = out_dir / REPORT_CSV
    if not csv_path.is_file():
        raise CliError(
            "Relatorio CSV nao encontrado: %s. Rode a traducao antes do retry."
            % csv_path
        )

    if selected_item_ids is None:
        label = ", ".join(sorted(statuses))
        selected_ids = select_ids_from_report(csv_path, statuses)
        if not selected_ids:
            print("Nenhum item com status %s no relatorio; nada a re-traduzir." % label)
            _, existing_rows, _ = read_csv_ordered(csv_path)
            counts = Counter(
                str(row.get("status") or "failed") for row in existing_rows.values()
            )
            artifacts = [("translationCsv", csv_path)]
            md_path = out_dir / REPORT_MD
            if md_path.is_file():
                artifacts.append(("translationReport", md_path))
            return _legacy_or_result(
                CommandResult(0, dict(counts), artifacts), return_result
            )
    else:
        selected_ids = set(selected_item_ids)
        label = "item_ids=" + ",".join(selected_item_ids)

    scan_path = Path(args.scan)
    if not scan_path.is_file():
        raise CliError("Arquivo de scan nao encontrado: %s" % scan_path)
    rows, _skipped = load_rows(scan_path)
    chosen_rows = [row for row in rows if str(row.get("item_id")) in selected_ids]
    print(
        "Retry: %d item(ns) com status %s no relatorio; %d presente(s) no scan."
        % (len(selected_ids), label, len(chosen_rows))
    )
    if not chosen_rows:
        print("ERRO: nenhum item selecionado foi encontrado no scan informado.")
        return _legacy_or_result(
            CommandResult(
                2,
                {},
                [],
                "Nenhum item selecionado foi encontrado no scan informado.",
            ),
            return_result,
        )

    tm_path = None
    tm_global_path = None
    if args.force_engine:
        print(
            "retry --force-engine: memoria de traducao bypassada; "
            "itens selecionados vao direto ao motor."
        )
    else:
        tm_path = args.tm
        tm_global_path = args.tm_global

    # Backup do CSV original em memoria ANTES de run_translate sobrescreve-lo
    _orig_header, orig_by_id, orig_order = read_csv_ordered(csv_path)

    result = run_translate(
        scan_path=scan_path,
        out_dir=out_dir,
        tm_path=tm_path,
        engine=engine,
        dry_run=False,
        limit=None,
        tm_global_path=tm_global_path,
        rows_override=chosen_rows,
        events=events,
        tm_db_path=None if args.force_engine else args.tm_db,
    )

    # --- merge: preservar linhas originais nao re-traduzidas ---
    retried_csv = result["csv_path"]
    final_counts = Counter()
    artifacts = []
    if retried_csv is not None and retried_csv.is_file():
        merge_csv_after_retry(orig_by_id, orig_order, retried_csv, retried_csv)
        # Regenerar MD a partir do CSV mergesado (contagens completas)
        merged_header, merged_by_id, merged_order = read_csv_ordered(retried_csv)
        merged_records = []
        statuses = Counter()
        for item_id in merged_order:
            row = merged_by_id[item_id]
            merged_records.append(
                {
                    "row": row,
                    "status": str(row.get("status") or "failed"),
                }
            )
            statuses[str(row.get("status") or "failed")] += 1
        # Reconstruir records no formato esperado por write_md_report
        md_records = []
        for rec in merged_records:
            r = rec["row"]
            md_records.append(
                {
                    "row": {
                        "item_id": r.get("item_id", ""),
                        "file": r.get("file", ""),
                        "line": r.get("line", ""),
                    },
                    "status": rec["status"],
                    "notes": [n.strip() for n in r.get("notes", "").split(";") if n.strip()],
                }
            )
        write_md_report(out_dir, md_records, statuses, scan_path,
                        derive_root(chosen_rows) or out_dir, _now_iso())
        final_counts = statuses
        artifacts = [
            ("translationCsv", retried_csv),
            ("translationReport", out_dir / REPORT_MD),
        ]

    return _legacy_or_result(
        CommandResult(0, dict(final_counts), artifacts), return_result
    )


def cmd_retry_cli(argv):
    parser = argparse.ArgumentParser(
        prog="python -m tradutordgames.pipeline retry",
        description=(
            "Re-traduz apenas os itens failed/needs_review de um relatorio "
            "existente, regravando o CSV/MD ao final."
        ),
    )
    parser.add_argument(
        "--scan", required=True, help="Arquivo JSONL original do extrator."
    )
    parser.add_argument(
        "--out-dir",
        required=True,
        help="Pasta da copia traduzida que ja contem translation_report.csv.",
    )
    parser.add_argument(
        "--statuses",
        default="failed,needs_review",
        help=(
            "Status que serao re-traduzidos, separados por virgula "
            "(padrao: failed,needs_review; validos: %s)." % ", ".join(STATUS_ORDER)
        ),
    )
    parser.add_argument(
        "--tm-db",
        default=None,
        help="Indice SQLite persistente (path explicito fornecido pelo host).",
    )
    parser.add_argument(
        "--item-ids",
        default=None,
        help="Lista fechada de item_ids autorizados, separados por virgula.",
    )
    parser.add_argument(
        "--force-engine",
        action="store_true",
        help="Ignora toda memoria de traducao e envia os itens ao motor.",
    )
    parser.add_argument(
        "--tm", default=None, help="Memoria por-jogo usada na cadeia normal."
    )
    parser.add_argument(
        "--tm-global", default=None, help="Cache global usado na cadeia normal."
    )
    parser.add_argument(
        "--engine-url",
        default=None,
        help="URL base compativel com OpenAI (padrao Ollama local).",
    )
    parser.add_argument(
        "--engine-model", default=None, help="Modelo usado pelo motor de traducao."
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=DEFAULT_CHUNK_SIZE,
        help=(
            "Textos por requisicao ao motor (de %d a %d; padrao %d)."
            % (MIN_CHUNK_SIZE, MAX_CHUNK_SIZE, DEFAULT_CHUNK_SIZE)
        ),
    )
    add_events_jsonl_argument(parser)
    args = parser.parse_args(argv)
    events = writer_from_args(args)
    try:
        selected_item_ids = None
        statuses = None
        if args.item_ids is not None:
            selected_item_ids = validate_retry_item_ids(
                Path(args.out_dir) / REPORT_CSV,
                _parse_item_ids(args.item_ids),
            )
        else:
            # Status invalido precisa falhar ANTES de construir o motor
            # (mesma filosofia do --chunk-size fora de faixa).
            statuses = _parse_statuses(args.statuses)
        engine = _build_engine(args.chunk_size, args.engine_url, args.engine_model)
        result = cmd_retry(
            args,
            engine,
            statuses,
            selected_item_ids,
            events=events,
            return_result=True,
        )
    except CliError as exc:
        print("ERRO: %s" % exc)
        events.emit("error", message=str(exc), exitCode=exc.exit_code)
        return exc.exit_code
    _emit_command_result(events, result)
    return result.exit_code


def cmd_reapply(args, events=None, return_result=False):
    """Reaplica traducoes ja registradas, sem consultar memoria ou motor."""
    scan_path = Path(args.scan)
    out_dir = Path(args.out_dir)
    csv_path = out_dir / REPORT_CSV
    if not scan_path.is_file():
        raise CliError("Arquivo de scan nao encontrado: %s" % scan_path)
    if not csv_path.is_file():
        raise CliError(
            "Relatorio CSV nao encontrado: %s. Rode a traducao antes de reaplicar."
            % csv_path
        )

    _header, original_by_id, original_order = read_csv_ordered(csv_path)
    rows, _skipped = load_rows(scan_path)
    # IDs sao sequenciais e podem mudar quando uma varredura e refeita com
    # outra opcao. O CSV e a fonte de verdade da reaplicacao: ele conserva o
    # arquivo, linha/chave JSON, texto e traducao originais. O scan atual so
    # fornece raiz e encoding por arquivo; o applier ainda confirma o texto
    # no arquivo antes de qualquer escrita.
    scan_by_file = {}
    for scanned in rows:
        rel_file = str(scanned.get("file") or "").replace("\\", "/")
        if rel_file and rel_file not in scan_by_file:
            scan_by_file[rel_file] = scanned
    selected_rows = []
    records = []
    missing_files = []
    for item_id in original_order:
        saved = original_by_id[item_id]
        translated = str(saved.get("translated") or "")
        if not translated.strip():
            continue
        rel_file = str(saved.get("file") or "").replace("\\", "/")
        scanned = scan_by_file.get(rel_file)
        if scanned is None:
            missing_files.append(rel_file)
            continue
        row = dict(scanned)
        row.update({
            "item_id": item_id,
            "file": str(saved.get("file") or ""),
            "line": saved.get("line") or 0,
            "source_key": str(saved.get("source_key") or ""),
            "text": str(saved.get("source") or ""),
        })
        selected_rows.append(row)
        records.append({
            "row": row,
            "key": str(saved.get("source") or "").strip(),
            "translated": translated,
            "origin": "tm" if str(saved.get("status") or "").strip() == "tm_hit" else "llm",
            "fail_note": None,
            "repair_notes": [],
        })

    if missing_files:
        raise CliError(
            "O scan atual nao contem metadados para arquivos do relatorio: %s."
            % ", ".join(sorted(set(missing_files))[:5])
        )
    if not selected_rows:
        raise CliError("O relatorio nao possui traducoes reaplicaveis.")
    src_root = derive_root(selected_rows)
    if src_root is None or not src_root.is_dir():
        raise CliError("Raiz do jogo nao encontrada nas linhas do scan.")

    if events is not None:
        events.emit("progress", completed=0, total=len(selected_rows))
    audits = appliers.apply_to_copy(build_rows_by_file(records), src_root, out_dir)
    finalize_records(records, audits, engine_error=None)
    statuses = Counter(record["status"] for record in records)
    write_csv_report(out_dir, records)
    merge_csv_after_retry(original_by_id, original_order, csv_path, csv_path)
    _merged_header, merged_by_id, merged_order = read_csv_ordered(csv_path)
    merged_statuses = Counter(
        str(merged_by_id[item_id].get("status") or "failed")
        for item_id in merged_order
    )
    md_records = [
        {
            "row": {
                "item_id": row.get("item_id", ""),
                "file": row.get("file", ""),
                "line": row.get("line", ""),
            },
            "status": str(row.get("status") or "failed"),
            "notes": [note.strip() for note in str(row.get("notes") or "").split(";") if note.strip()],
        }
        for row in (merged_by_id[item_id] for item_id in merged_order)
    ]
    md_path = write_md_report(out_dir, md_records, merged_statuses, scan_path, src_root, _now_iso())
    result = CommandResult(
        0,
        dict(merged_statuses),
        [("translationCsv", csv_path), ("translationReport", md_path)],
    )
    if events is not None:
        events.emit("progress", completed=len(selected_rows), total=len(selected_rows))
        _emit_command_result(events, result)
    return _legacy_or_result(result, return_result)


def cmd_reapply_cli(argv):
    parser = argparse.ArgumentParser(
        prog="python -m tradutordgames.pipeline reapply",
        description="Reaplica traducoes existentes sem chamar memoria ou motor.",
    )
    parser.add_argument("--scan", required=True, help="Arquivo JSONL original do extrator.")
    parser.add_argument("--out-dir", required=True, help="Pasta com translation_report.csv.")
    add_events_jsonl_argument(parser)
    args = parser.parse_args(argv)
    events = writer_from_args(args)
    try:
        return cmd_reapply(args, events=events)
    except CliError as exc:
        print("ERRO: %s" % exc)
        events.emit("error", message=str(exc), exitCode=exc.exit_code)
        return exc.exit_code


# ---------------------------------------------------------------------------
# Subcomando no-tokens: traducao apenas com memoria/glossario
# ---------------------------------------------------------------------------

NO_TOKENS_CSV = "no_tokens_report.csv"
NO_TOKENS_MD = "pendencias.md"
NO_TOKENS_STATUS_ORDER = ("tm_hit", "pending")


def cmd_no_tokens(
    scan_path,
    out_dir,
    engine_name,
    tm_path=None,
    tm_global_path=None,
    events=None,
    tm_db_path=None,
):
    """Gera pacote usando apenas memoria/glossario existente, sem chamar LLM.

    Le o scan JSONL e, para cada row, consulta o TranslationDB (por hash) e
    o ChainedTM. Textos com HIT: status=tm_hit. Textos NOVOS: status=pending.
    Gera CSV ``no_tokens_report.csv`` e relatorio ``pendencias.md``.

    Exit code: 0 se todos traduzidos, 1 se ha pendencias.
    """
    scan_path = Path(scan_path)
    out_dir = Path(out_dir)
    if not scan_path.is_file():
        raise CliError("Arquivo de scan nao encontrado: %s" % scan_path)

    rows, skipped = load_rows(scan_path)
    if not rows:
        raise CliError("Nenhuma linha valida no arquivo de scan: %s" % scan_path)

    # Monta a cadeia de TM (por-jogo + global, mesma logica do translate)
    game_tm = TMStore(tm_path) if tm_path else None
    global_tm = TMStore(tm_global_path) if tm_global_path else None
    game_root = derive_root(rows) or scan_path.parent
    sqlite_tm = (
        SQLiteTM(tm_db_path, rows, game_root, engine_name) if tm_db_path else None
    )
    stores = [
        store for store in (sqlite_tm, global_tm, game_tm) if store is not None
    ]
    if len(stores) > 1:
        tm = ChainedTM(stores)
    elif stores:
        tm = stores[0]
    else:
        tm = None

    # Classifica cada row
    records = []
    seen_keys = set()
    for row in rows:
        key = str(row.get("text") or "").strip()
        if not key:
            continue

        hit = None
        if tm is not None:
            raw_hit = tm.lookup(key)
            if isinstance(raw_hit, tuple):
                hit = raw_hit[0] if raw_hit[0] else None
            else:
                hit = raw_hit

        if hit:
            status = "tm_hit"
            translated = hit
            notes = "traducao encontrada na memoria"
        else:
            status = "pending"
            translated = ""
            notes = "precisa de traducao externa"

        records.append({
            "row": row,
            "key": key,
            "status": status,
            "translated": translated,
            "notes": notes,
        })

    # Grava CSV
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / NO_TOKENS_CSV
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["item_id", "status", "file", "line", "source_key",
                        "source", "translated", "notes"],
        )
        writer.writeheader()
        for rec in records:
            row = rec["row"]
            writer.writerow({
                "item_id": str(row.get("item_id") or ""),
                "status": rec["status"],
                "file": str(row.get("file") or ""),
                "line": _line_number(row.get("line")),
                "source_key": str(row.get("source_key") or ""),
                "source": rec["key"],
                "translated": rec["translated"],
                "notes": rec["notes"],
            })

    # Contagens
    total = len(records)
    translated_count = sum(1 for r in records if r["status"] == "tm_hit")
    pending_count = sum(1 for r in records if r["status"] == "pending")

    # Gera pendencias.md
    md_path = out_dir / NO_TOKENS_MD
    created = _now_iso()
    md_lines = [
        "# Relatorio de pendencias (no-tokens)",
        "",
        "- Gerado em: %s" % created,
        "- Origem: %s" % scan_path,
        "- Engine name: %s" % engine_name,
        "",
        "## Resumo",
        "",
        "- Total de textos: %d" % total,
        "- Traduzidos por TM/DB: %d" % translated_count,
        "- Pendentes de traducao: %d" % pending_count,
        "",
    ]

    if pending_count > 0:
        md_lines.append("## Pendentes (top 50)")
        md_lines.append("")
        # Agrupa pendentes por arquivo
        pending_by_file = {}
        for rec in records:
            if rec["status"] == "pending":
                file_key = str(rec["row"].get("file") or "desconhecido")
                pending_by_file.setdefault(file_key, []).append(rec)

        shown = 0
        for file_key in sorted(pending_by_file.keys()):
            if shown >= 50:
                break
            md_lines.append("### %s" % file_key)
            md_lines.append("")
            for rec in pending_by_file[file_key]:
                if shown >= 50:
                    break
                line_num = rec["row"].get("line", "?")
                md_lines.append(
                    "- Linha %s: %s" % (line_num, rec["key"][:200])
                )
                shown += 1
            md_lines.append("")
    else:
        md_lines.append("Nenhum texto pendente. Todos ja possuem traducao na memoria.")
        md_lines.append("")

    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    if events is not None:
        events.emit("progress", completed=0, total=total)
        events.emit("progress", completed=total, total=total)
        events.emit("artifact", kind="noTokensCsv", path=str(csv_path))
        events.emit("artifact", kind="pendingReport", path=str(md_path))
        events.emit(
            "summary",
            outcome="needs_review" if pending_count else "succeeded",
            counts={"tm_hit": translated_count, "pending": pending_count},
        )

    print("Resumo: tm_hit=%d pending=%d" % (translated_count, pending_count))
    print("CSV: %s" % csv_path)
    print("Relatorio: %s" % md_path)

    if pending_count > 0:
        if sqlite_tm is not None:
            sqlite_tm.close()
        return 1
    if sqlite_tm is not None:
        sqlite_tm.close()
    return 0


def cmd_no_tokens_cli(argv):
    parser = argparse.ArgumentParser(
        prog="python -m tradutordgames.pipeline no-tokens",
        description=(
            "Gera pacote de traducao usando apenas memoria/glossario "
            "existente, sem chamar LLM. Lista pendencias."
        ),
    )
    parser.add_argument(
        "--scan", required=True, help="Arquivo JSONL produzido pelo extrator."
    )
    parser.add_argument(
        "--out-dir", required=True,
        help="Pasta de saida do relatorio e CSV.",
    )
    parser.add_argument(
        "--engine-name", required=True,
        help="Nome identificador do engine/jogo (usado no relatorio).",
    )
    parser.add_argument(
        "--tm", default=None, help="Arquivo JSONL da memoria de traducao (opcional)."
    )
    parser.add_argument(
        "--tm-global", default=None,
        help="Arquivo JSONL do cache global entre jogos (opcional).",
    )
    parser.add_argument(
        "--tm-db",
        default=None,
        help="Indice SQLite persistente (path explicito fornecido pelo host).",
    )
    add_events_jsonl_argument(parser)
    args = parser.parse_args(argv)
    events = writer_from_args(args)
    try:
        return cmd_no_tokens(
            scan_path=args.scan,
            out_dir=args.out_dir,
            engine_name=args.engine_name,
            tm_path=args.tm,
            tm_global_path=args.tm_global,
            events=events,
            tm_db_path=args.tm_db,
        )
    except CliError as exc:
        print("ERRO: %s" % exc)
        events.emit("error", message=str(exc), exitCode=exc.exit_code)
        return exc.exit_code


# ---------------------------------------------------------------------------
# Subcomando low-cost: traducao seletiva com filtros
# ---------------------------------------------------------------------------

LOW_COST_CSV = "low_cost_report.csv"
LOW_COST_MD = "low_cost_report.md"


def cmd_low_cost(
    scan_path,
    out_dir,
    chunk_size=DEFAULT_CHUNK_SIZE,
    threshold=3,
    engine_url=None,
    engine_model=None,
    engine=None,
    tm_path=None,
    tm_global_path=None,
    events=None,
    tm_db_path=None,
):
    """Traduz apenas textos novos, repetidos de alto impacto ou ambiguo.

    Filtra o scan usando ``classify_lowcost`` e envia ao LLM somente o
    subconjunto filtrado. Textos com hit no TM sao gravados direto.
    Textos que nao atendem criterios sao marcados como skip.

    Gera CSV ``low_cost_report.csv`` e relatorio ``low_cost_report.md``.
    """
    scan_path = Path(scan_path)
    out_dir = Path(out_dir)
    if not scan_path.is_file():
        raise CliError("Arquivo de scan nao encontrado: %s" % scan_path)

    rows, skipped = load_rows(scan_path)
    if not rows:
        raise CliError("Nenhuma linha valida no arquivo de scan: %s" % scan_path)

    # Monta TM
    game_tm = TMStore(tm_path) if tm_path else None
    global_tm = TMStore(tm_global_path) if tm_global_path else None
    game_root = derive_root(rows) or scan_path.parent
    sqlite_tm = SQLiteTM(tm_db_path, rows, game_root) if tm_db_path else None
    stores = [
        store for store in (sqlite_tm, global_tm, game_tm) if store is not None
    ]
    if len(stores) > 1:
        tm = ChainedTM(stores)
    elif stores:
        tm = stores[0]
    else:
        tm = None

    # Classifica
    to_translate, skip_items, tm_hits = classify_lowcost(rows, tm, threshold)

    # Constroi records para CSV (tm_hits direto)
    records = []
    for rec in tm_hits:
        records.append({
            "row": rec["row"],
            "key": rec["key"],
            "translated": rec["translated"],
            "origin": "tm",
            "status": "tm_hit",
            "notes": "traducao encontrada na memoria",
        })

    # Registros de skip
    for rec in skip_items:
        records.append({
            "row": rec["row"],
            "key": rec["key"],
            "translated": "",
            "origin": None,
            "status": "skip",
            "notes": "texto nao atende criterios de alto impacto",
        })

    # Traduzir: envia ao LLM se houver engine e itens
    llm_translations = {}
    if to_translate and engine is not None:
        keys_to_send = [item["key"] for item in to_translate]
        if keys_to_send:
            warm_up_engine(engine)
            try:
                resilient = getattr(engine, "translate_batch_resilient", None)
                if resilient is not None:
                    outputs, failed_indices = resilient(keys_to_send)
                    failed_set = set(failed_indices or [])
                    for idx, key in enumerate(keys_to_send):
                        if idx not in failed_set:
                            llm_translations[key] = outputs[idx]
                else:
                    outputs = engine.translate_batch(keys_to_send)
                    for key, target in zip(keys_to_send, outputs):
                        llm_translations[key] = target
            except TranslationError as exc:
                print("AVISO: motor falhou: %s" % _ascii(exc))

    # Adiciona registros LLM
    for item in to_translate:
        translated = llm_translations.get(item["key"], "")
        if translated:
            status = "llm"
            origin = "llm"
            notes = "traduzido por LLM (%s)" % ", ".join(item["reasons"])
        else:
            status = "failed"
            origin = None
            reasons_str = ", ".join(item.get("reasons", []))
            notes = "falha na traducao ou motor indisponivel"
            if reasons_str:
                notes += " [%s]" % reasons_str
        records.append({
            "row": item["row"],
            "key": item["key"],
            "translated": translated,
            "origin": origin,
            "status": status,
            "notes": notes,
        })

    # Ordena por (file, line)
    def _sort_key(rec):
        row = rec["row"]
        return (str(row.get("file") or ""), _line_number(row.get("line")))

    records.sort(key=_sort_key)

    # Grava CSV
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / LOW_COST_CSV
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["item_id", "status", "file", "line", "source_key",
                        "source", "translated", "notes"],
        )
        writer.writeheader()
        for rec in records:
            row = rec["row"]
            writer.writerow({
                "item_id": str(row.get("item_id") or ""),
                "status": rec["status"],
                "file": str(row.get("file") or ""),
                "line": _line_number(row.get("line")),
                "source_key": str(row.get("source_key") or ""),
                "source": rec["key"],
                "translated": rec.get("translated", ""),
                "notes": rec.get("notes", ""),
            })

    # Contagens
    status_counts = Counter(r["status"] for r in records)
    created = _now_iso()

    # Grava MD
    md_path = out_dir / LOW_COST_MD
    md_lines = [
        "# Relatorio low-cost",
        "",
        "- Gerado em: %s" % created,
        "- Origem: %s" % scan_path,
        "- Threshold de repeticao: %d" % threshold,
        "",
        "## Resumo por status",
        "",
    ]
    for name in ("tm_hit", "llm", "skip", "failed"):
        md_lines.append("- %s: %d" % (name, status_counts.get(name, 0)))
    md_lines.extend([
        "",
        "## Detalhamento",
        "",
        "- Textos com hit no TM (sem tokens): %d" % status_counts.get("tm_hit", 0),
        "- Textos enviados ao LLM: %d" % len(to_translate),
        "- Textos skippados (baixa prioridade): %d" % len(skip_items),
        "",
    ])

    if status_counts.get("failed", 0) > 0:
        md_lines.append("## Falhas na traducao")
        md_lines.append("")
        for rec in records:
            if rec["status"] == "failed":
                md_lines.append(
                    "- %s | %s | linha %s | %s"
                    % (
                        rec["row"].get("item_id"),
                        rec["row"].get("file"),
                        rec["row"].get("line"),
                        rec.get("notes", "sem detalhes"),
                    )
                )
        md_lines.append("")

    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    # Grava novos pares na TM
    new_pairs = []
    for rec in records:
        if rec["status"] == "llm" and rec.get("translated"):
            new_pairs.append({
                "source": rec["key"],
                "target": rec["translated"],
                "file": str(rec["row"].get("file") or ""),
                "item_id": str(rec["row"].get("item_id") or ""),
            })
    if new_pairs and game_tm is not None:
        game_tm.add_many(new_pairs)
    if new_pairs and global_tm is not None:
        game_id = str(out_dir.name or "").strip() or "jogo"
        global_tm.add_many(with_global_file_prefix(new_pairs, game_id))
    if new_pairs and sqlite_tm is not None:
        sqlite_tm.add_many(new_pairs)

    print(
        "Resumo: tm_hit=%d llm=%d skip=%d failed=%d"
        % (
            status_counts.get("tm_hit", 0),
            status_counts.get("llm", 0),
            status_counts.get("skip", 0),
            status_counts.get("failed", 0),
        )
    )
    print("CSV: %s" % csv_path)
    print("Relatorio: %s" % md_path)
    if game_tm is not None:
        print("Memoria de traducao: %s | novos pares: %d" % (tm_path, len(new_pairs)))
    if global_tm is not None:
        print("Memoria global: %s | novos pares: %d" % (tm_global_path, len(new_pairs)))

    if events is not None:
        total = len(records)
        events.emit("progress", completed=0, total=total)
        events.emit("progress", completed=total, total=total)
        events.emit("artifact", kind="lowCostCsv", path=str(csv_path))
        events.emit("artifact", kind="lowCostReport", path=str(md_path))
        events.emit("summary", outcome="succeeded", counts=dict(status_counts))

    if sqlite_tm is not None:
        sqlite_tm.close()
    return 0


def cmd_low_cost_cli(argv):
    parser = argparse.ArgumentParser(
        prog="python -m tradutordgames.pipeline low-cost",
        description=(
            "Traduz apenas textos novos, repetidos de alto impacto ou "
            "ambiguo (CJK denso). Textos com hit no TM sao gravados direto."
        ),
    )
    parser.add_argument(
        "--scan", required=True, help="Arquivo JSONL produzido pelo extrator."
    )
    parser.add_argument(
        "--out-dir", required=True,
        help="Pasta de saida do relatorio e CSV.",
    )
    parser.add_argument(
        "--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE,
        help="Textos por requisicao ao motor (de %d a %d; padrao %d)."
        % (MIN_CHUNK_SIZE, MAX_CHUNK_SIZE, DEFAULT_CHUNK_SIZE),
    )
    parser.add_argument(
        "--threshold", type=int, default=3,
        help="Ocorrencias minimas para considerar texto repetido (padrao 3).",
    )
    parser.add_argument(
        "--engine-url", default=None,
        help="URL base compativel com OpenAI (padrao Ollama local).",
    )
    parser.add_argument(
        "--engine-model", default=None,
        help="Modelo usado pelo motor de traducao.",
    )
    parser.add_argument(
        "--tm", default=None, help="Arquivo JSONL da memoria de traducao (opcional)."
    )
    parser.add_argument(
        "--tm-global", default=None,
        help="Arquivo JSONL do cache global entre jogos (opcional).",
    )
    parser.add_argument(
        "--tm-db",
        default=None,
        help="Indice SQLite persistente (path explicito fornecido pelo host).",
    )
    add_events_jsonl_argument(parser)
    args = parser.parse_args(argv)
    events = writer_from_args(args)
    try:
        engine = None
        if args.engine_url or args.engine_model:
            engine = _build_engine(args.chunk_size, args.engine_url, args.engine_model)
        return cmd_low_cost(
            scan_path=args.scan,
            out_dir=args.out_dir,
            chunk_size=args.chunk_size,
            threshold=args.threshold,
            engine_url=args.engine_url,
            engine_model=args.engine_model,
            engine=engine,
            tm_path=args.tm,
            tm_global_path=args.tm_global,
            events=events,
            tm_db_path=args.tm_db,
        )
    except CliError as exc:
        print("ERRO: %s" % exc)
        events.emit("error", message=str(exc), exitCode=exc.exit_code)
        return exc.exit_code


# ---------------------------------------------------------------------------
# Subcomando discover-models: lista os modelos disponiveis na maquina
# ---------------------------------------------------------------------------

# Somente o servidor local padrao e sondado. Varrer portas alheias (LM
# Studio, vLLM, Kobold) custaria um probe com timeout por porta a cada
# abertura da tela e traria falso positivo de servico nao relacionado; a
# URL segue editavel na interface para quem usa outro backend.
DISCOVERY_TIMEOUT_SECONDS = 3
DISCOVERY_LABEL = "Ollama"


def _fetch_models(base_url, timeout=DISCOVERY_TIMEOUT_SECONDS):
    """Le ``{base_url}/models`` e devolve ``(modelos, erro)``.

    Endpoint padrao de servidores compativeis com OpenAI. Ordem alfabetica
    para a lista da interface ficar estavel entre execucoes. Nunca levanta:
    servidor apagado devolve ``([], "<motivo>")``.
    """
    url = base_url.rstrip("/") + "/models"
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return [], "HTTP %d ao consultar %s" % (exc.code, url)
    except Exception as exc:  # noqa: BLE001 - servidor ausente nao e fatal
        return [], "sem resposta em %s: %s" % (
            url,
            str(exc).encode("ascii", "replace").decode("ascii"),
        )
    entries = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        return [], "resposta inesperada de %s" % url
    models = sorted(
        {
            str(entry["id"])
            for entry in entries
            if isinstance(entry, dict) and entry.get("id")
        }
    )
    return models, None


def cmd_discover_models(engine_url=None, stream=None):
    """Escreve em stdout o JSON com os modelos encontrados na maquina.

    Formato: ``{"servers": [{"baseUrl", "label", "models", "reachable",
    "error"}], "defaultBaseUrl", "defaultModel"}``. Sai com 0 mesmo sem
    nenhum servidor no ar: "nada encontrado" e um resultado valido que a
    interface precisa mostrar, nao um erro de execucao.
    """
    # A URL passa pela MESMA normalizacao do motor: descobrir modelos numa
    # URL e traduzir noutra reintroduziria o 404 que o usuario acabou de ver
    # resolvido na lista. O valor normalizado volta em "defaultBaseUrl" para
    # a interface gravar a correcao na preferencia.
    base_url = normalize_engine_base_url(engine_url or DEFAULT_ENGINE_URL)
    models, error = _fetch_models(base_url)
    server = {
        "baseUrl": base_url,
        "label": DISCOVERY_LABEL,
        "models": models,
        "reachable": error is None,
        "error": error,
    }
    # Preferencia: o modelo padrao, se instalado; senao o primeiro da lista.
    default_model = DEFAULT_ENGINE_MODEL if DEFAULT_ENGINE_MODEL in models else None
    if default_model is None and models:
        default_model = models[0]
    result = {
        "servers": [server],
        "defaultBaseUrl": base_url,
        "defaultModel": default_model,
    }
    json.dump(result, stream or sys.stdout, ensure_ascii=False)
    (stream or sys.stdout).write("\n")
    return 0


def cmd_discover_models_cli(argv):
    parser = argparse.ArgumentParser(
        prog="python -m tradutordgames.pipeline discover-models",
        description=(
            "Lista em JSON os modelos disponiveis no servidor local "
            "compativel com OpenAI (padrao Ollama)."
        ),
    )
    parser.add_argument(
        "--engine-url", default=None,
        help="URL base a sondar (padrao %s)." % DEFAULT_ENGINE_URL,
    )
    args = parser.parse_args(argv)
    return cmd_discover_models(engine_url=args.engine_url)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "apply":
        return cmd_apply_cli(argv[1:])
    if argv and argv[0] == "restore":
        return cmd_restore_cli(argv[1:])
    if argv and argv[0] == "retry":
        return cmd_retry_cli(argv[1:])
    if argv and argv[0] == "reapply":
        return cmd_reapply_cli(argv[1:])
    if argv and argv[0] == "discover-models":
        return cmd_discover_models_cli(argv[1:])
    if argv and argv[0] == "no-tokens":
        return cmd_no_tokens_cli(argv[1:])
    if argv and argv[0] == "low-cost":
        return cmd_low_cost_cli(argv[1:])
    return cmd_translate_cli(argv)


if __name__ == "__main__":
    sys.exit(main())
