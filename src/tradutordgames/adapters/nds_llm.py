# -*- coding: utf-8 -*-
"""Proposta de traducao via LLM remoto para o ``MSG.PAK`` do Sunburst.

Componente da Fase 5: le as linhas ``status == "todo"`` de um export/mapa
JSONL, envia em lotes pequenos para um servidor compativel com OpenAI
(OpenRouter por padrao), valida cada resposta e grava a PROPOSTA em
``reports/nds_sunburst/llm/<lote>.jsonl``.

Limites do modulo
-----------------
- NUNCA escreve em ``translations/nds_sunburst/ptbr.jsonl`` nem na ROM: a
  proposta e material de revisao; promover para o mapa e decisao do dev.
- A chave vem de ``OPENROUTER_API_KEY`` (nunca de arquivo do projeto). Sem
  chave o CLI para com exit 2 e mensagem clara.
- ``nds_translate.check_translation``/``tag_sequence`` validam as tags e
  (com ``--rom`` ou ``TRADUTORDGAMES_NDS_ROM``) a largura em pixels; o
  charset aceito e ASCII imprimivel + os acentos gravados na fonte
  (``ACCENTED_CHARS``) + os glifos extras (``EXTRA_GLYPHS``, o ``!``).
- Cada linha do lote carrega ``usage`` do LOTE (tokens/custo repetidos em
  todas as linhas): some pela primeira linha, nao pela soma do arquivo.
- Biblioteca padrao apenas. Mensagens em pt-BR sem acento.

Formato de cada linha da proposta::

    {"group": 39, "index": 0, "jp": "...", "pt": "...",
     "status": "ok", "note": "", "usage": {...}}

A PRIMEIRA linha de cada arquivo e o cabecalho do lote (auditoria)::

    {"tipo": "cabecalho", "lote": 1, "model": "...", "base_url": "...",
     "gerado_em": "2026-11-11T10:00:00-03:00"}

Ler o lote, portanto, e pular a linha do cabecalho. Um arquivo de lote nunca
e sobrescrito: se ``lote_0001.jsonl`` ja existe, o runner recusa e pede outro
``--out-dir``.

``status`` usa o mesmo vocabulario do mapa: ``ok`` (pronta), ``review``
(problema detectado na validacao) e ``skip`` (linha que nao e japones).
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from tradutordgames.adapters.nds import GLYPHS, NdsError, NdsRom
from tradutordgames.adapters.nds_write import (
    ACCENTED_CHARS,
    EXTRA_GLYPHS,
    NttFont,
    build_glyphs,
)
from tradutordgames.adapters.nds_translate import (
    DEFAULT_FONT,
    check_translation,
    glyph_advances,
    tag_sequence,
)
from tradutordgames.errors import TranslationError
from tradutordgames.llm_engine import OpenAICompatEngine
from tradutordgames.prompt import SKIP_MARKER, build_system_prompt

__all__ = [
    "ALLOWED_CHARS",
    "DEFAULT_BASE_URL",
    "DEFAULT_CHUNK_SIZE",
    "DEFAULT_GLOSSARY",
    "DEFAULT_MODEL",
    "DEFAULT_REPORT_DIR",
    "build_engine",
    "classify",
    "load_glossary",
    "load_pending",
    "main",
    "translate_pending",
]

#: Endpoint compativel com OpenAI da OpenRouter (receita do ds-translate).
DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"

#: Modelo remoto padrao; ``--model`` ou ``OPENROUTER_MODEL`` sobrepoem.
DEFAULT_MODEL = "openai/gpt-4o-mini"

#: Tamanho do lote: 5 linhas reduzem truncamento e facilitam revisar.
DEFAULT_CHUNK_SIZE = 5

#: Pasta da proposta (``reports/`` esta no .gitignore).
DEFAULT_REPORT_DIR = Path("reports") / "nds_sunburst" / "llm"

#: Glossario do projeto (``origem = traducao`` por linha).
DEFAULT_GLOSSARY = Path("docs") / "glossary_sunburst.txt"

#: Temperatura da receita (baixa variacao para consistencia de glossario).
DEFAULT_TEMPERATURE = 0.3

#: Prazo por item da chamada remota; o engine divide pelo chunk real.
REMOTE_TIMEOUT_PER_ITEM_SECONDS = 60

def _project_root() -> Path:
    """Raiz do projeto: primeiro ancestral do modulo com ``pyproject.toml``.

    Ancorar a protecao aqui (e nao no CWD) impede que rodar o runner de outra
    pasta libere escrita dentro de ``translations/``.
    """
    for parent in Path(__file__).resolve().parents:
        if (parent / "pyproject.toml").exists():
            return parent
    return Path.cwd()


#: Raiz que o runner nunca pode usar como destino da proposta.
PROTECTED_ROOT = _project_root() / "translations"

#: Titulo/referer exigidos pelo OpenRouter (analytics do provedor).
APP_TITLE = "TradutorDGames"
HTTP_REFERER = "https://github.com/tradutordgames/TradutorDGames"

#: Tags do MSG.PAK removidas antes da checagem de charset: sao consumidas no
#: build e nunca viram glifo.
_TAG_STRIP_RE = re.compile(r"\{0x[0-9A-Fa-f]{4}\}|\{BR\}|\{END\}|\{TERM\}|\{\}")

#: Charset real da fonte: tudo que ``GLYPHS`` (ASCII, pontuacao, ``…``, ``？``,
#: kana), os acentos gravados e os glifos extras desenham. Derivar da fonte
#: evita aprovar caractere que o build recusaria por falta de glifo.
ALLOWED_CHARS = (
    frozenset(GLYPHS.values())
    | frozenset(char for char, _base, _accent, _region in ACCENTED_CHARS)
    | frozenset(glyph[0] for glyph in EXTRA_GLYPHS)
)


# ---------------------------------------------------------------------------
# Entrada
# ---------------------------------------------------------------------------


def load_pending(path: str) -> List[dict]:
    """Linhas ``status == "todo"`` do export/mapa, na ordem do arquivo.

    Diferente de ``nds_translate.load_map``, ``todo`` NAO e um status do mapa
    final: aqui ele e o marcador de trabalho pendente e precisa sobreviver a
    leitura. Par repetido fica com a primeira ocorrencia (export ja e unico).
    """
    file_path = Path(path)
    if not file_path.exists():
        raise NdsError("arquivo de trabalho nao encontrado: %s" % path)
    rows: List[dict] = []
    seen = set()
    for line in file_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict):
            continue
        group = record.get("group")
        index = record.get("index")
        jp = record.get("jp")
        if record.get("status") != "todo":
            continue
        if not isinstance(group, int) or isinstance(group, bool):
            continue
        if not isinstance(index, int) or isinstance(index, bool):
            continue
        if not isinstance(jp, str) or not jp.strip():
            continue
        key = (group, index)
        if key in seen:
            continue
        seen.add(key)
        rows.append({"group": group, "index": index, "jp": jp})
    return rows


def load_glossary(path: str) -> Dict[str, str]:
    """Le ``origem = traducao`` por linha (ignora vazio e comentario ``#``)."""
    file_path = Path(path)
    if not file_path.exists():
        raise NdsError("glossario nao encontrado: %s" % path)
    glossary: Dict[str, str] = {}
    for line in file_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        source, separator, target = line.partition("=")
        if not separator:
            continue
        source = source.strip()
        target = target.strip()
        if source and target:
            glossary[source] = target
    return glossary


# ---------------------------------------------------------------------------
# Motor
# ---------------------------------------------------------------------------


def build_engine(
    model: Optional[str] = None,
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
    glossary: Optional[Dict[str, str]] = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    retries: int = 2,
) -> OpenAICompatEngine:
    """Monta o engine OpenRouter (Bearer + headers da receita + glossario)."""
    chunk_size = max(1, int(chunk_size))
    key = api_key or os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise NdsError(
            "defina OPENROUTER_API_KEY no ambiente para chamar o OpenRouter"
        )
    prompt = build_system_prompt(glossary=glossary)
    return OpenAICompatEngine(
        base_url=base_url or os.environ.get("OPENROUTER_BASE_URL") or DEFAULT_BASE_URL,
        model=model or os.environ.get("OPENROUTER_MODEL") or DEFAULT_MODEL,
        timeout=REMOTE_TIMEOUT_PER_ITEM_SECONDS * chunk_size,
        retries=retries,
        chunk_size=chunk_size,
        temperature=DEFAULT_TEMPERATURE,
        api_key=key,
        extra_headers={
            "HTTP-Referer": os.environ.get("OPENROUTER_HTTP_REFERER") or HTTP_REFERER,
            "X-Title": APP_TITLE,
        },
        system_prompt=prompt,
    )


# ---------------------------------------------------------------------------
# Validacao
# ---------------------------------------------------------------------------


def classify(
    source: str,
    target: str,
    advances: Optional[Dict[str, int]] = None,
) -> Tuple[str, str]:
    """(status, nota) da proposta para uma linha do mapa.

    ``skip`` quando o motor respondeu ``SKIP`` (linha nao japonesa);
    ``review`` para vazio, tags trocadas, ``{BR}`` a mais que o original,
    caractere fora do charset da fonte ou (com ``advances``) qualquer
    problema do ``check_translation``; ``ok`` quando passa em tudo.
    """
    if not (target or "").strip():
        return "review", "sem resposta do motor"
    if target.strip().upper() == SKIP_MARKER:
        return "skip", "linha nao japonesa (SKIP do motor)"
    problems: List[str] = []
    if tag_sequence(source) != tag_sequence(target):
        problems.append(
            "tags diferentes: original %s / traducao %s"
            % ("".join(tag_sequence(source)), "".join(tag_sequence(target)))
        )
    # ``tag_sequence`` ignora {BR} (e marcador de linha, nao de controle).
    # Mesma regra do ``check`` oficial: a traducao pode usar MENOS quebras
    # (texto curto em pt-BR), nunca mais do que o original.
    if target.count("{BR}") > source.count("{BR}"):
        problems.append(
            "quebras {BR} a mais: original %d / traducao %d"
            % (source.count("{BR}"), target.count("{BR}"))
        )
    plain = _TAG_STRIP_RE.sub("", target)
    stray = sorted({char for char in plain if char not in ALLOWED_CHARS})
    if stray:
        problems.append("caractere fora do charset: %s" % "".join(stray))
    if not problems and advances is not None:
        problems = check_translation(source, target, advances)
    if problems:
        return "review", "; ".join(problems)
    return "ok", ""


def advances_for_rom(rom_path: str, font_path: str = DEFAULT_FONT) -> Dict[str, int]:
    """Tabela ``caractere -> avanco`` da fonte da caixa de dialogo da ROM."""
    rom = NdsRom.load(rom_path)
    record = rom.find_file(font_path)
    if record is None:
        raise NdsError("fonte nao encontrada: %s" % font_path)
    font = NttFont.parse(rom.read(record.offset, record.size))
    return glyph_advances(font, build_glyphs(font))


# ---------------------------------------------------------------------------
# Gravacao da proposta
# ---------------------------------------------------------------------------


def _ensure_output_dir(path) -> Path:
    """Valida o destino da proposta e cria a pasta; recusa ``translations/``."""
    target = Path(path).resolve()
    protected = PROTECTED_ROOT.resolve()
    if target == protected or protected in target.parents:
        raise NdsError(
            "destino protegido: a proposta nao pode ser gravada em "
            "translations/ (%s)" % path
        )
    target.mkdir(parents=True, exist_ok=True)
    return target


def _take_usage(engine) -> dict:
    """Consumo do ultimo lote (tokens/custo); zeros quando o engine nao expoe."""
    getter = getattr(engine, "take_usage", None)
    if getter is None:
        return {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "cost": 0.0,
        }
    return getter()


def _write_batch(
    records: Sequence[dict], dest: Path, header: Optional[dict] = None
) -> None:
    """Grava o lote (cabecalho + linhas); recusa sobrescrever arquivo.

    Auditoria vale mais que conveniencia: um ``lote_0001.jsonl`` existente
    pode ter sido revisado, entao o runner nunca o substitui em silencio.
    """
    if dest.exists():
        raise NdsError(
            "proposta ja existe: %s (apague o arquivo ou use outro --out-dir)"
            % dest
        )
    lines = [header] if header else []
    with open(dest, "x", encoding="utf-8", newline="\n") as handle:
        for record in lines + list(records):
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def _batch_header(engine, batch_number: int) -> dict:
    """Cabecalho auditavel do lote (modelo, endpoint e data/hora local)."""
    return {
        "tipo": "cabecalho",
        "lote": batch_number,
        "model": getattr(engine, "model", ""),
        "base_url": getattr(engine, "base_url", ""),
        "gerado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def translate_pending(
    rows: Iterable[dict],
    engine,
    out_dir=DEFAULT_REPORT_DIR,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    advances: Optional[Dict[str, int]] = None,
    start_batch: int = 1,
) -> dict:
    """Traduz as linhas, grava um JSONL por lote e devolve o resumo.

    ``rows`` vem de ``load_pending``. Cada arquivo comeca com o cabecalho do
    lote (modelo, endpoint, data/hora) e nao substitui arquivo existente.
    Falha de um item (ou de um chunk) nao derruba o lote: a linha entra como
    ``review`` com a nota do motivo, do mesmo jeito que o modo resiliente do
    engine.
    """
    chunk_size = max(1, int(chunk_size))
    rows = list(rows)
    target = _ensure_output_dir(out_dir)
    summary = {
        "lotes": 0,
        "ok": 0,
        "review": 0,
        "skip": 0,
        "arquivos": [],
        "usage": {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "cost": 0.0,
        },
    }
    batch_number = max(1, int(start_batch))
    for start in range(0, len(rows), chunk_size):
        batch = rows[start : start + chunk_size]
        texts = [row["jp"] for row in batch]
        reasons: Dict[int, str] = {}
        translations, failed = engine.translate_batch_resilient(
            texts, collect_reasons=reasons
        )
        usage = _take_usage(engine)
        records = []
        for offset, row in enumerate(batch):
            if offset in failed:
                status = "review"
                note = reasons.get(offset, "motor de traducao indisponivel")
                pt = ""
            else:
                status, note = classify(row["jp"], translations[offset], advances)
                pt = "" if status == "skip" else translations[offset].strip()
            records.append(
                {
                    "group": row["group"],
                    "index": row["index"],
                    "jp": row["jp"],
                    "pt": pt,
                    "status": status,
                    "note": note,
                    "usage": dict(usage),
                }
            )
            summary[status] += 1
        dest = target / ("lote_%04d.jsonl" % batch_number)
        _write_batch(records, dest, _batch_header(engine, batch_number))
        summary["arquivos"].append(str(dest))
        summary["lotes"] += 1
        for key in summary["usage"]:
            summary["usage"][key] += usage.get(key, 0)
        batch_number += 1
    return summary


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _parse_args(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="nds_llm",
        description=(
            "Gera PROPOSTA de traducao das linhas status todo do Sunburst "
            "via OpenRouter. Nunca escreve no mapa oficial nem na ROM."
        ),
    )
    parser.add_argument("--map", required=True, help="export/mapa JSONL")
    parser.add_argument("--out-dir", default=str(DEFAULT_REPORT_DIR))
    parser.add_argument("--glossary", help="glossario 'origem = traducao'")
    parser.add_argument("--model", help="modelo do OpenRouter")
    parser.add_argument("--base-url", help="endpoint compativel com OpenAI")
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=DEFAULT_CHUNK_SIZE,
        help="linhas por lote (padrao %d)" % DEFAULT_CHUNK_SIZE,
    )
    parser.add_argument("--limit", type=int, default=0, help="maximo de linhas")
    parser.add_argument(
        "--rom",
        help="ROM de origem para validar a largura em pixels (opcional)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="so conta as linhas pendentes, sem chamar o motor",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    try:
        rows = load_pending(args.map)
        if args.limit and args.limit > 0:
            rows = rows[: args.limit]
        if not rows:
            print("nenhuma linha com status todo em %s" % args.map)
            return 0
        if args.dry_run:
            print("%d linhas pendentes em %s" % (len(rows), args.map))
            return 0

        if args.glossary:
            glossary = load_glossary(args.glossary)
        elif DEFAULT_GLOSSARY.exists():
            glossary = load_glossary(str(DEFAULT_GLOSSARY))
        else:
            glossary = {}
            print("glossario padrao ausente: %s" % DEFAULT_GLOSSARY)

        advances = None
        rom_path = args.rom or os.environ.get("TRADUTORDGAMES_NDS_ROM")
        if rom_path:
            advances = advances_for_rom(rom_path)
        else:
            print("sem ROM: validacao de largura em pixels desativada")
        engine = build_engine(
            model=args.model,
            base_url=args.base_url,
            glossary=glossary,
            chunk_size=args.chunk_size,
        )
        summary = translate_pending(
            rows,
            engine,
            out_dir=args.out_dir,
            chunk_size=args.chunk_size,
            advances=advances,
        )
    except (NdsError, TranslationError, OSError, ValueError) as exc:
        print(str(exc))
        return 2 if isinstance(exc, NdsError) else 1

    for path in summary["arquivos"]:
        print("proposta gravada em %s" % path)
    usage = summary["usage"]
    print(
        "lotes %d, ok %d, review %d, skip %d"
        % (summary["lotes"], summary["ok"], summary["review"], summary["skip"])
    )
    print(
        "tokens prompt %d, completion %d, total %d, custo US$ %.6f"
        % (
            usage["prompt_tokens"],
            usage["completion_tokens"],
            usage["total_tokens"],
            usage["cost"],
        )
    )
    print("mapa oficial e ROM nao foram alterados")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
