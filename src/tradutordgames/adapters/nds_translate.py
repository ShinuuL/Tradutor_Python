# -*- coding: utf-8 -*-
"""Traducao em lote do ``MSG.PAK`` do Digimon Story Sunburst.

Componente da Fase 4: le um mapa de traducao em JSONL
(``grupo``/``indice`` -> texto PT-BR), valida cada string contra o original
e monta uma ROM nova com ``nds_write.repack_rom``. A ROM de origem nunca e
alterada.

Contrato
--------
- O mapa usa ``group`` e ``index`` como chave estavel (o mesmo par lido por
  ``MsgDocument.entry``); reordenar o mapa nao muda nada.
- ``check`` recusa a string que nao preserve a sequencia de tags do original
  (``{BR}``, ``{0xXXXX}``), que passe da largura da caixa em pixels ou que
  use caractere sem glifo na fonte.
- ``build`` so grava a ROM quando nao ha erro; as strings sem traducao
  continuam em japones.
- Os subcomandos de diagnostico ``stats``, ``kanji``, ``dupes`` e
  ``placeholders`` so leem o MSG.PAK: escrevem relatorio apenas quando
  recebem ``--out`` (ou ``--emit-skip``), senao imprimem no stdout.
- Biblioteca padrao apenas. Mensagens em pt-BR sem acento.

Formato de cada linha do JSONL::

    {"group": 39, "index": 0, "jp": "...", "pt": "...", "status": "ok"}

``status`` aceita ``ok`` (pronta), ``review`` (traduzida, pede releitura) e
``skip`` (mantem o japones de proposito).
"""

import argparse
import csv
import io
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from tradutordgames.adapters.nds import GLYPHS, MSG_PAK_NAME, NdsError, NdsRom
from tradutordgames.adapters.nds_write import (
    MsgDocument,
    NttFont,
    build_glyphs,
    extend_font,
    repack_rom,
)

__all__ = [
    "BOX_WIDTH",
    "DEFAULT_FONT",
    "DEFAULT_MENU_FONT",
    "PLACEHOLDER_WIDTH",
    "Translation",
    "apply_translations",
    "build_rom",
    "check_translation",
    "coverage",
    "export_source",
    "find_duplicates",
    "find_placeholders",
    "glyph_advances",
    "is_format_tag",
    "kanji_report",
    "line_width",
    "load_map",
    "main",
    "stats_report",
    "tokenize",
]

#: Largura maxima de uma linha na caixa de dialogo, em pixels. Medida no
#: proprio jogo: a linha mais larga do MSG.PAK original tem 193 px (24
#: caracteres de largura cheia).
BOX_WIDTH = 192

#: Largura reservada para ``{0xFFED}`` (nome do jogador), que o jogo
#: substitui em tempo de execucao.
PLACEHOLDER_WIDTH = 48

DEFAULT_FONT = "dat/font/font00.ntt"

#: Fonte usada pelos menus/telas de sistema do jogo. Tem 320 glifos (teto
#: 0x13F na ROM original), por isso os codigos de acento (0x13C..0x156)
#: precisam ser gravados nela tambem, senao os menus mostram caixa branca.
DEFAULT_MENU_FONT = "dat/font/font_dg.ntt"

STATUSES = ("ok", "review", "skip")

_TAG_RE = re.compile(r"\{0x[0-9A-Fa-f]{4}\}|\{BR\}|\{END\}|\{TERM\}")
_PLACEHOLDER_TAGS = ("{0xFFED}", "{0x00F9}", "{0xFFF2}")

#: Faixa dos codigos de kanji ainda nao identificados no GLYPHS.
KANJI_RANGE = (0x00F6, 0x013B)

#: Pasta padrao dos relatorios; ``reports/`` esta no .gitignore.
REPORT_DIR = Path("reports") / "nds_sunburst"

_REPORT_COMMANDS = ("dupes", "kanji", "placeholders", "stats")

#: Mesmo caractere repetido 4+ vezes do inicio ao fim (padding de tela).
_REPEAT_RE = re.compile(r"^(.)\1{3,}$")

#: Entrada de dados do menu, com o numero do slot no fim.
_DATA_ENTRY_RE = re.compile(r"^データ みにゅうりょく[0-9]{4}$")

#: Item de enciclopedia que o jogo mostra sem uso previsto.
_UNUSED_ENCYCLOPEDIA = "ずかん みしよう"


@dataclass(frozen=True)
class Translation:
    """Uma entrada do mapa de traducao."""

    group: int
    index: int
    jp: str
    pt: str
    status: str = "ok"
    note: str = ""

    @property
    def key(self) -> Tuple[int, int]:
        return (self.group, self.index)

    def to_record(self) -> dict:
        record = {
            "group": self.group,
            "index": self.index,
            "jp": self.jp,
            "pt": self.pt,
            "status": self.status,
        }
        if self.note:
            record["note"] = self.note
        return record


# ---------------------------------------------------------------------------
# Mapa JSONL
# ---------------------------------------------------------------------------


def load_map(path: str) -> Dict[Tuple[int, int], Translation]:
    """Le o mapa JSONL. Ultima ocorrencia de um par vence.

    Linhas invalidas sao ignoradas para nao derrubar o build inteiro; o
    ``check`` mostra quantas ficaram de fora.
    """
    entries: Dict[Tuple[int, int], Translation] = {}
    file_path = Path(path)
    if not file_path.exists():
        raise NdsError("mapa de traducao nao encontrado: %s" % path)
    for number, line in enumerate(
        file_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        item = _record_to_translation(record)
        if item is not None:
            entries[item.key] = item
    return entries


def _record_to_translation(record) -> Optional[Translation]:
    if not isinstance(record, dict):
        return None
    group = record.get("group")
    index = record.get("index")
    pt = record.get("pt")
    if not isinstance(group, int) or isinstance(group, bool):
        return None
    if not isinstance(index, int) or isinstance(index, bool):
        return None
    if not isinstance(pt, str):
        return None
    jp = record.get("jp")
    status = record.get("status") or "ok"
    if status not in STATUSES:
        status = "ok"
    note = record.get("note") or ""
    return Translation(
        group=group,
        index=index,
        jp=jp if isinstance(jp, str) else "",
        pt=pt,
        status=status,
        note=note if isinstance(note, str) else "",
    )


def export_source(
    document: MsgDocument,
    groups: Sequence[int],
    known: Optional[Dict[Tuple[int, int], Translation]] = None,
) -> List[dict]:
    """Monta as linhas de trabalho (``jp`` + ``pt`` ja existente) por grupo."""
    known = known or {}
    rows: List[dict] = []
    for group in groups:
        if group < 0 or group >= len(document.groups):
            raise NdsError("grupo inexistente: %d" % group)
        for index, entry in enumerate(document.groups[group]):
            jp = entry.text
            item = known.get((group, index))
            rows.append(
                {
                    "group": group,
                    "index": index,
                    "jp": jp,
                    "pt": item.pt if item else "",
                    "status": item.status if item else "todo",
                }
            )
    return rows


def write_rows(rows: Iterable[dict], path: str) -> int:
    """Grava as linhas de trabalho em JSONL UTF-8 (sobrescreve o destino)."""
    dest = Path(path)
    if str(dest.parent):
        dest.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with open(dest, "w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            count += 1
    return count


def append_translations(items: Iterable[Translation], path: str) -> int:
    """Acrescenta entradas ao mapa (append-only, uma linha por string)."""
    dest = Path(path)
    if str(dest.parent):
        dest.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with open(dest, "a", encoding="utf-8", newline="\n") as handle:
        for item in items:
            handle.write(
                json.dumps(item.to_record(), ensure_ascii=False) + "\n"
            )
            count += 1
    return count


# ---------------------------------------------------------------------------
# Validacao
# ---------------------------------------------------------------------------


def tokenize(text: str) -> List[str]:
    """Separa tags e caracteres: ``['{0xFFEE}', 'A', 'B', '{BR}']``."""
    tokens: List[str] = []
    position = 0
    while position < len(text):
        match = _TAG_RE.match(text, position)
        if match:
            tokens.append(match.group(0))
            position = match.end()
            continue
        tokens.append(text[position])
        position += 1
    return tokens


def is_format_tag(token: str) -> bool:
    """Tag que precisa ser preservada (controle ou marcador), nao texto."""
    if token in ("{BR}", "{END}", "{TERM}"):
        return True
    if not token.startswith("{0x"):
        return False
    code = int(token[3:-1], 16)
    return code >= 0xFFE9 or 0x00F9 <= code <= 0x0100


def tag_sequence(text: str) -> List[str]:
    """Tags de formato do texto, na ordem (``{BR}`` fica de fora).

    Kanji (0xF6..0x13B) sao caracteres de texto, nao tags: a traducao pode
    troca-los pela palavra em portugues sem quebrar nada.
    """
    return [
        token
        for token in tokenize(text)
        if token.startswith("{0x") and is_format_tag(token)
    ]


def glyph_advances(font: NttFont, glyphs: Optional[Dict[int, str]] = None) -> Dict[str, int]:
    """Tabela ``caractere -> avanco em px`` da fonte original + acentos.

    Montada uma vez por documento: ``line_width`` recebe o dicionario para
    nao reconstruir a tabela de glifos a cada caractere.
    """
    table: Dict[str, int] = {}
    for code, char in GLYPHS.items():
        if char in table:
            continue
        table[char] = font.glyph(code).advance
    for code, char in (glyphs or {}).items():
        table[char] = font.glyph(code).advance
    return table


def line_width(text: str, advances: Dict[str, int]) -> int:
    """Largura em pixels de uma linha, com a fonte estendida."""
    width = 0
    for token in tokenize(text):
        if token in ("{BR}", "{END}", "{TERM}"):
            continue
        if token.startswith("{0x"):
            if token in _PLACEHOLDER_TAGS:
                width += PLACEHOLDER_WIDTH
            continue
        try:
            width += advances[token]
        except KeyError as exc:
            raise NdsError("caractere sem glifo na fonte: %r" % token) from exc
    return width


def check_translation(
    source: str,
    target: str,
    advances: Dict[str, int],
    box_width: int = BOX_WIDTH,
    max_extra_lines: int = 0,
) -> List[str]:
    """Devolve os problemas de uma traducao; lista vazia = aprovada."""
    problems: List[str] = []
    if not target.strip():
        return ["traducao vazia"]
    source_tags = tag_sequence(source)
    target_tags = tag_sequence(target)
    if source_tags != target_tags:
        problems.append(
            "tags diferentes: original %s / traducao %s"
            % ("".join(source_tags), "".join(target_tags))
        )
    source_lines = source.count("{BR}") + 1
    target_lines = target.count("{BR}") + 1
    if target_lines > source_lines + max_extra_lines:
        problems.append(
            "linhas demais: %d (original %d, limite %d)"
            % (target_lines, source_lines, source_lines + max_extra_lines)
        )
    source_line_list = source.split("{BR}")
    for number, line in enumerate(target.split("{BR}"), start=1):
        if not line.strip():
            # Linha vazia so e aceita se o original tambem esta vazia na mesma
            # posicao (caixas com linha de respiro para sprites, ex.: tela de
            # genero com 3 linhas).
            if (
                number <= len(source_line_list)
                and not source_line_list[number - 1].strip()
            ):
                continue
            problems.append("linha %d vazia" % number)
            continue
        try:
            width = line_width(line, advances)
        except NdsError as exc:
            problems.append("linha %d: %s" % (number, exc))
            continue
        if width > box_width:
            problems.append(
                "linha %d larga demais: %d px (limite %d)" % (number, width, box_width)
            )
        if line != line.strip():
            problems.append("linha %d com espaco sobrando nas pontas" % number)
    return problems


# ---------------------------------------------------------------------------
# Aplicacao
# ---------------------------------------------------------------------------


@dataclass
class ApplyReport:
    """Resumo da aplicacao do mapa no documento."""

    applied: List[Tuple[int, int]] = None
    skipped: List[Tuple[int, int]] = None
    problems: List[Tuple[int, int, List[str]]] = None
    unknown: List[Tuple[int, int]] = None

    def __post_init__(self):
        self.applied = self.applied or []
        self.skipped = self.skipped or []
        self.problems = self.problems or []
        self.unknown = self.unknown or []

    @property
    def ok(self) -> bool:
        return not self.problems and not self.unknown


def apply_translations(
    document: MsgDocument,
    entries: Dict[Tuple[int, int], Translation],
    font: NttFont,
    glyphs: Optional[Dict[int, str]] = None,
    box_width: int = BOX_WIDTH,
    max_extra_lines: int = 0,
) -> ApplyReport:
    """Valida e aplica o mapa inteiro no documento, sem tocar no disco."""
    glyphs = glyphs or {}
    advances = glyph_advances(font, glyphs)
    report = ApplyReport()
    for key in sorted(entries):
        item = entries[key]
        group, index = key
        try:
            source = document.text(group, index)
        except NdsError:
            report.unknown.append(key)
            continue
        if item.status == "skip":
            report.skipped.append(key)
            continue
        problems = check_translation(
            source, item.pt, advances, box_width, max_extra_lines
        )
        if problems:
            report.problems.append((group, index, problems))
            continue
        document.set_text(group, index, item.pt, glyphs)
        report.applied.append(key)
    return report


def coverage(
    document: MsgDocument, applied: Iterable[Tuple[int, int]]
) -> List[Tuple[int, int, int]]:
    """(grupo, traduzidas, total) por grupo, contando so o que foi aplicado."""
    counts: Dict[int, int] = {}
    totals: Dict[int, int] = {}
    for group, items in enumerate(document.groups):
        if not items:
            continue
        totals[group] = len(items)
        counts[group] = 0
    for group, _index in applied:
        if group in counts:
            counts[group] += 1
    return [(g, counts[g], totals[g]) for g in sorted(totals)]


# ---------------------------------------------------------------------------
# Relatorios (somente leitura)
# ---------------------------------------------------------------------------


def _iter_entries(document: MsgDocument) -> Iterable[Tuple[int, int, str]]:
    """(grupo, indice, texto) de todo o documento, na ordem do MSG.PAK."""
    for group, items in enumerate(document.groups):
        for index, entry in enumerate(items):
            yield group, index, entry.text


def _tag_code(token: str) -> Optional[int]:
    """Codigo hexadecimal de um token ``{0xXXXX}``; ``None`` se nao for."""
    if token.startswith("{0x") and token.endswith("}"):
        return int(token[3:-1], 16)
    return None


def _kanji_code(token: str) -> Optional[int]:
    """Codigo do token se ele estiver na faixa de kanji ``0x00F6..0x013B``.

    A faixa se sobrepoe a ``0x00F9..0x0100`` (controles inline), que
    continuam contados aqui: a leitura de cada codigo e decisao do dev.
    """
    code = _tag_code(token)
    if code is None or not KANJI_RANGE[0] <= code <= KANJI_RANGE[1]:
        return None
    return code


def _count_kanji(text: str) -> int:
    """Ocorrencias de ``{0x00F6}``..``{0x013B}``."""
    total = 0
    for token in tokenize(text):
        if _kanji_code(token) is not None:
            total += 1
    return total


def _count_tags(text: str) -> int:
    """Ocorrencias de ``{BR}``, ``0xFFE9..0xFFF2`` e ``0x00F9..0x0100``."""
    total = 0
    for token in tokenize(text):
        if token == "{BR}":
            total += 1
            continue
        code = _tag_code(token)
        if code is None:
            continue
        if 0xFFE9 <= code <= 0xFFF2 or 0x00F9 <= code <= 0x0100:
            total += 1
    return total


def _text_width(text: str, advances: Dict[str, int]) -> int:
    """Maior largura entre as linhas do texto (0 se algum caractere escapar)."""
    width = 0
    for line in text.split("{BR}"):
        try:
            width = max(width, line_width(line, advances))
        except NdsError:
            continue
    return width


def stats_report(
    document: MsgDocument,
    advances: Dict[str, int],
    entries: Optional[Dict[Tuple[int, int], Translation]] = None,
) -> dict:
    """Panorama por grupo: volume, largura, status, kanji e tags.

    ``advances`` vem de ``glyph_advances(font, build_glyphs(font))``. Sem
    mapa, todo par conta como ``todo``. Strings vazias (so espaco) ficam de
    fora de ``strings`` e dos status, mas entram em ``unicas`` como texto
    vazio - assim os numeros batem com o levantamento do jogo. O documento
    nao e alterado.
    """
    entries = entries or {}
    rows: List[dict] = []
    unique_all = set()
    for group, items in enumerate(document.groups):
        texts = set()
        row = {
            "group": group,
            "strings": 0,
            "unicas": 0,
            "chars": 0,
            "px_max": 0,
            "ok": 0,
            "review": 0,
            "skip": 0,
            "todo": 0,
            "kanji": 0,
            "tags": 0,
        }
        for index, entry in enumerate(items):
            raw = entry.text
            text = raw.strip()
            texts.add(text)
            if not text:
                continue
            row["strings"] += 1
            row["chars"] += len(raw)
            row["kanji"] += _count_kanji(raw)
            row["tags"] += _count_tags(raw)
            row["px_max"] = max(row["px_max"], _text_width(raw, advances))
            item = entries.get((group, index))
            row[item.status if item else "todo"] += 1
        row["unicas"] = len(texts)
        unique_all |= texts
        rows.append(row)

    totals = {
        "strings": sum(row["strings"] for row in rows),
        "unicas": len(unique_all),
        "chars": sum(row["chars"] for row in rows),
        "px_max": max((row["px_max"] for row in rows), default=0),
        "ok": sum(row["ok"] for row in rows),
        "review": sum(row["review"] for row in rows),
        "skip": sum(row["skip"] for row in rows),
        "todo": sum(row["todo"] for row in rows),
        "kanji": sum(row["kanji"] for row in rows),
        "tags": sum(row["tags"] for row in rows),
        "cobertura": 0.0,
    }
    done = totals["ok"] + totals["review"]
    if totals["strings"]:
        totals["cobertura"] = round(100.0 * done / totals["strings"], 1)
    return {"grupos": rows, "totais": totals}


_STATS_FIELDS = (
    "group",
    "strings",
    "unicas",
    "chars",
    "px_max",
    "ok",
    "review",
    "skip",
    "todo",
    "kanji",
    "tags",
)


def _stats_table(report: dict) -> str:
    """Tabela de texto, alinhada para o terminal."""
    lines = [
        "%5s %8s %7s %7s %7s %5s %5s %5s %5s %6s %6s"
        % (
            "grupo",
            "strings",
            "unicas",
            "chars",
            "px_max",
            "ok",
            "rev",
            "skip",
            "todo",
            "kanji",
            "tags",
        )
    ]
    for row in report["grupos"]:
        lines.append(
            "%5d %8d %7d %7d %7d %5d %5d %5d %5d %6d %6d"
            % tuple(row[field] for field in _STATS_FIELDS)
        )
    totals = report["totais"]
    lines.append(
        "%5s %8d %7d %7d %7d %5d %5d %5d %5d %6d %6d"
        % (
            "total",
            totals["strings"],
            totals["unicas"],
            totals["chars"],
            totals["px_max"],
            totals["ok"],
            totals["review"],
            totals["skip"],
            totals["todo"],
            totals["kanji"],
            totals["tags"],
        )
    )
    lines.append(
        "cobertura ok+review: %.1f%% (%d strings de %d)"
        % (
            totals["cobertura"],
            totals["ok"] + totals["review"],
            totals["strings"],
        )
    )
    return "\n".join(lines)


def _stats_markdown(report: dict) -> str:
    lines = [
        "# Panorama do MSG.PAK",
        "",
        "| grupo | strings | unicas | chars | px_max | ok | review | skip | todo "
        "| kanji | tags |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: "
        "| ---: | ---: |",
    ]
    for row in report["grupos"]:
        lines.append(
            "| %d | %d | %d | %d | %d | %d | %d | %d | %d | %d | %d |"
            % tuple(row[field] for field in _STATS_FIELDS)
        )
    totals = report["totais"]
    lines += [
        "",
        "## Totais",
        "",
        "- strings: %d" % totals["strings"],
        "- unicas: %d" % totals["unicas"],
        "- chars: %d" % totals["chars"],
        "- kanji: %d" % totals["kanji"],
        "- tags: %d" % totals["tags"],
        "- ok: %d, review: %d, skip: %d, todo: %d"
        % (totals["ok"], totals["review"], totals["skip"], totals["todo"]),
        "- cobertura geral (ok+review): %.1f%%" % totals["cobertura"],
    ]
    return "\n".join(lines)


def _stats_json(report: dict) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2)


def kanji_report(
    document: MsgDocument,
    minimum: int = 1,
    contexts: int = 5,
    groups: Optional[Sequence[int]] = None,
) -> List[dict]:
    """Inventario dos codigos de kanji, com exemplos de contexto.

    Nao adivinha o caractere: so organiza a evidencia para o dev preencher a
    leitura. ``groups`` restringe os grupos varridos (padrao: todos).
    """
    allowed = set(groups) if groups else None
    found: Dict[int, dict] = {}
    for group, index, text in _iter_entries(document):
        if allowed is not None and group not in allowed:
            continue
        hits: Dict[int, int] = {}
        for token in tokenize(text):
            code = _kanji_code(token)
            if code is not None:
                hits[code] = hits.get(code, 0) + 1
        for code, count in hits.items():
            item = found.setdefault(
                code, {"ocorrencias": 0, "strings": 0, "grupos": set(), "exemplos": []}
            )
            item["ocorrencias"] += count
            item["strings"] += 1
            item["grupos"].add(group)
            item["exemplos"].append((count, group, index, text))

    records: List[dict] = []
    for code in sorted(found):
        item = found[code]
        exemplos = sorted(item["exemplos"], key=lambda e: (-e[0], e[1], e[2]))
        records.append(
            {
                "code": "0x%04X" % code,
                "ocorrencias": item["ocorrencias"],
                "strings": item["strings"],
                "grupos": sorted(item["grupos"]),
                "exemplos": [
                    {"group": group, "index": index, "text": text}
                    for _count, group, index, text in exemplos[:contexts]
                ],
            }
        )
    records.sort(key=lambda record: (-record["ocorrencias"], record["code"]))
    return [record for record in records if record["ocorrencias"] >= minimum]


def _short(text: str, limit: int = 48) -> str:
    """Resume o texto para caber numa celula de tabela."""
    text = text.replace("|", "\\|")
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _kanji_markdown(records: Sequence[dict]) -> str:
    lines = [
        "# Kanji do MSG.PAK (0x00F6..0x013B)",
        "",
        "| codigo | ocorrencias | strings | grupos | exemplo |",
        "| --- | ---: | ---: | --- | --- |",
    ]
    for record in records:
        exemplo = ""
        if record["exemplos"]:
            first = record["exemplos"][0]
            exemplo = "g%d i%d: %s" % (
                first["group"],
                first["index"],
                _short(first["text"]),
            )
        lines.append(
            "| %s | %d | %d | %s | %s |"
            % (
                record["code"],
                record["ocorrencias"],
                record["strings"],
                ", ".join(str(group) for group in record["grupos"]),
                exemplo,
            )
        )
    return "\n".join(lines)


def _kanji_csv(records: Sequence[dict]) -> str:
    rows = []
    for record in records:
        rows.append(
            {
                "code": record["code"],
                "ocorrencias": record["ocorrencias"],
                "strings": record["strings"],
                "grupos": ";".join(str(group) for group in record["grupos"]),
                "exemplos": "; ".join(
                    "%d:%d" % (exemplo["group"], exemplo["index"])
                    for exemplo in record["exemplos"]
                ),
            }
        )
    return _csv_text(rows, ("code", "ocorrencias", "strings", "grupos", "exemplos"))


def find_duplicates(
    document: MsgDocument,
    entries: Optional[Dict[Tuple[int, int], Translation]] = None,
    minimum: int = 2,
) -> List[dict]:
    """Clusters de texto cru repetido, com sugestao vinda do mapa.

    O mapa so e lido: quando um membro tem ``pt`` com status ``ok`` ou
    ``review``, o texto dele vira ``sugestao`` do cluster.
    """
    entries = entries or {}
    clusters: Dict[str, List[Tuple[int, int]]] = {}
    for group, index, text in _iter_entries(document):
        clusters.setdefault(text, []).append((group, index))

    records: List[dict] = []
    for text, keys in clusters.items():
        if len(keys) < minimum:
            continue
        keys = sorted(keys)
        record = {
            "jp": text,
            "count": len(keys),
            "keys": [list(key) for key in keys],
            "sugestao": "",
            "sugestao_de": [],
        }
        for key in keys:
            item = entries.get(key)
            if item and item.pt and item.status in ("ok", "review"):
                record["sugestao"] = item.pt
                record["sugestao_de"] = list(key)
                break
        records.append(record)
    records.sort(key=lambda record: (-record["count"], record["keys"][0]))
    return records


def _dupes_markdown(records: Sequence[dict]) -> str:
    lines = [
        "# Duplicatas do MSG.PAK",
        "",
        "| count | jp | chaves | sugestao |",
        "| ---: | --- | --- | --- |",
    ]
    for record in records:
        keys = ", ".join("g%d i%d" % (key[0], key[1]) for key in record["keys"][:3])
        if len(record["keys"]) > 3:
            keys += ", ..."
        lines.append(
            "| %d | %s | %s | %s |"
            % (
                record["count"],
                _short(record["jp"], 40),
                keys,
                _short(record["sugestao"], 40) if record["sugestao"] else "",
            )
        )
    return "\n".join(lines)


def find_placeholders(
    document: MsgDocument, pattern: Optional[str] = None
) -> List[dict]:
    """Strings que nao devem ser traduzidas, com o motivo da deteccao.

    ``pattern`` acrescenta a regra ``custom`` (regex aplicada no texto).
    """
    custom = None
    if pattern:
        try:
            custom = re.compile(pattern)
        except re.error as exc:
            raise NdsError("regex invalida: %s" % exc) from exc
    records: List[dict] = []
    for group, index, text in _iter_entries(document):
        motive = _placeholder_motive(text, custom)
        if motive is None:
            continue
        records.append(
            {"group": group, "index": index, "motivo": motive, "texto": text}
        )
    return records


def _placeholder_motive(text: str, custom=None) -> Optional[str]:
    """Primeiro motivo que casa, na ordem da tabela do plano."""
    if not text.strip():
        return "vazio"
    bare = _TAG_RE.sub("", text).strip()
    if not bare:
        return "so_tags"
    if not bare.strip("0123456789/%: "):
        return "so_digitos"
    if _UNUSED_ENCYCLOPEDIA in bare:
        return "enca_nao_usada"
    if _DATA_ENTRY_RE.match(bare):
        return "entrada_dados"
    if _REPEAT_RE.search(bare):
        return "repeticao"
    if custom is not None and custom.search(text):
        return "custom"
    return None


def _placeholders_markdown(records: Sequence[dict]) -> str:
    lines = [
        "# Placeholders do MSG.PAK",
        "",
        "| grupo | index | motivo | texto |",
        "| ---: | ---: | --- | --- |",
    ]
    for record in records:
        lines.append(
            "| %d | %d | %s | %s |"
            % (
                record["group"],
                record["index"],
                record["motivo"],
                _short(record["texto"]),
            )
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------


def build_rom(
    rom_path: str,
    out_path: str,
    entries: Dict[Tuple[int, int], Translation],
    font_path: str = DEFAULT_FONT,
    menu_font_path: Optional[str] = DEFAULT_MENU_FONT,
    box_width: int = BOX_WIDTH,
    max_extra_lines: int = 0,
) -> Tuple[object, ApplyReport, Dict[int, str]]:
    """Aplica o mapa e grava uma ROM nova; devolve (repack, relatorio, mapa).

    Alem da ``font00`` (caixa de dialogo), a fonte do menu (``font_dg``)
    recebe os mesmos codigos de acento/extra: o jogo codifica o texto do
    menu com os mesmos codigos, entao sem isso os acentos viram caixa
    branca. So entra no repack quando os bytes realmente mudam (mapa sem
    acento nao paga realocacao). ROM sem ``font_dg`` (fixtures) segue
    gravando so a ``font00``, com aviso no stderr.
    """
    rom = NdsRom.load(rom_path)
    record = rom.find_file(font_path)
    if record is None:
        raise NdsError("fonte nao encontrada: %s" % font_path)
    font_data = rom.read(record.offset, record.size)
    font = NttFont.parse(font_data)
    glyphs = build_glyphs(font)

    msg_record = rom.find_file(MSG_PAK_NAME)
    if msg_record is None:
        raise NdsError("MSG.PAK nao encontrado na ROM")
    document = MsgDocument.parse(
        rom.read(msg_record.offset, msg_record.size), msg_record.offset
    )
    report = apply_translations(
        document, entries, font, glyphs, box_width, max_extra_lines
    )
    if not report.ok:
        return None, report, glyphs

    replacements: Dict[str, bytes] = {
        font_path: font.build(),
        msg_record.path: document.build(),
    }
    if menu_font_path:
        menu_record = rom.find_file(menu_font_path)
        if menu_record is None:
            # Fixtures antigas nao tem a fonte do menu; o build segue com a
            # font00, mas o aviso e obrigatorio (stderr, nao stdout).
            print(
                "aviso: fonte do menu nao encontrada na ROM: %s" % menu_font_path,
                file=sys.stderr,
            )
        else:
            menu_data = rom.read(menu_record.offset, menu_record.size)
            menu_font = NttFont.parse(menu_data)
            # require_base: a fonte do menu tem ASCII; se faltar a letra base
            # de um acento, o erro precisa citar o codigo, nao gravar vazio.
            extend_font(menu_font, require_base=True)
            rebuilt = menu_font.build()
            # Sem mudanca real (mapa sem acento) nao entra no repack: incluir
            # bytes identicos so forcaria realocacao desnecessaria.
            if rebuilt != menu_data:
                replacements[menu_record.path] = rebuilt
    result = repack_rom(rom_path, out_path, replacements)
    return result, report, glyphs


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _csv_text(rows: Sequence[dict], fields: Sequence[str]) -> str:
    """Relatorio CSV com cabecalho, quebras ``\\n`` e sem linha final vazia."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(fields), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({field: row.get(field, "") for field in fields})
    return buffer.getvalue().rstrip("\n")


def _jsonl_text(rows: Iterable[dict]) -> str:
    """Uma linha JSON por registro, UTF-8 sem escape."""
    return "\n".join(json.dumps(row, ensure_ascii=False) for row in rows)


def _suffix(path: str) -> str:
    return Path(path).suffix.lower()


def _resolve_out(value: Optional[str], command: str, suffix: str) -> Optional[str]:
    """``--out`` sem valor usa ``reports/nds_sunburst/<comando>``; ``None`` = stdout."""
    if value is None:
        return None
    if value:
        return value
    return str(REPORT_DIR / (command + suffix))


def _write_text(text: str, path: str) -> str:
    """Grava o relatorio (sobrescreve o destino) e devolve o caminho usado."""
    dest = Path(path)
    if str(dest.parent):
        dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text + ("\n" if text else ""), encoding="utf-8")
    return str(dest)


def _parse_groups(spec: str) -> List[int]:
    groups: List[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start, end = part.split("-", 1)
            groups.extend(range(int(start), int(end) + 1))
        else:
            groups.append(int(part))
    return sorted(set(groups))


def _parse_args(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="nds_translate",
        description=(
            "Traducao em lote do MSG.PAK: exporta fonte, valida o mapa e "
            "monta a ROM nova. Nunca escreve na ROM de origem."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    export = sub.add_parser("export", help="exporta strings de trabalho")
    export.add_argument("--rom", required=True)
    export.add_argument("--out", required=True)
    export.add_argument("--groups", default="39-85")
    export.add_argument("--map", help="mapa existente para reaproveitar pt")

    check = sub.add_parser("check", help="valida o mapa contra a ROM")
    check.add_argument("--rom", required=True)
    check.add_argument("--map", required=True)
    check.add_argument("--boxes", action="store_true", help="mostra a cobertura")
    check.add_argument("--max-extra-lines", type=int, default=0)

    build = sub.add_parser("build", help="monta a ROM traduzida")
    build.add_argument("--rom", required=True)
    build.add_argument("--out", required=True)
    build.add_argument("--map", required=True)
    build.add_argument("--max-extra-lines", type=int, default=0)

    stats = sub.add_parser("stats", help="panorama do MSG.PAK por grupo")
    stats.add_argument("--rom", required=True)
    stats.add_argument("--map", help="mapa para contar ok/review/skip")
    stats.add_argument("--out", nargs="?", const="", help="destino (.md ou .json)")
    stats.add_argument("--json", action="store_true", help="stdout em JSON")

    kanji = sub.add_parser("kanji", help="inventario dos codigos de kanji")
    kanji.add_argument("--rom", required=True)
    kanji.add_argument("--min", type=int, default=1, help="ocorrencias minimas")
    kanji.add_argument("--contexts", type=int, default=5, help="exemplos por codigo")
    kanji.add_argument("--out", nargs="?", const="", help="destino (.md, .jsonl ou .csv)")
    kanji.add_argument("--groups", help="grupos a varrer (ex.: 39-85); padrao todos")

    dupes = sub.add_parser("dupes", help="textos repetidos para memoria de traducao")
    dupes.add_argument("--rom", required=True)
    dupes.add_argument("--map", help="mapa para sugerir pt ja pronto")
    dupes.add_argument("--min", type=int, default=2, help="tamanho minimo do cluster")
    dupes.add_argument("--out", nargs="?", const="", help="destino (.jsonl ou .md)")

    placeholders = sub.add_parser(
        "placeholders", help="strings que nao devem ser traduzidas"
    )
    placeholders.add_argument("--rom", required=True)
    placeholders.add_argument(
        "--out", nargs="?", const="", help="destino (.csv, .jsonl ou .md)"
    )
    placeholders.add_argument(
        "--emit-skip",
        nargs="?",
        const="",
        help="grava as linhas status skip em arquivo separado",
    )
    placeholders.add_argument("--pattern", help="regex extra para o motivo custom")

    return parser.parse_args(argv)


def _load_document(
    rom_path: str, font_path: str = DEFAULT_FONT
) -> Tuple[NdsRom, MsgDocument, NttFont]:
    rom = NdsRom.load(rom_path)
    record = rom.find_file(MSG_PAK_NAME)
    if record is None:
        raise NdsError("MSG.PAK nao encontrado na ROM")
    document = MsgDocument.parse(rom.read(record.offset, record.size), record.offset)
    font_record = rom.find_file(font_path)
    if font_record is None:
        raise NdsError("fonte nao encontrada: %s" % font_path)
    font = NttFont.parse(rom.read(font_record.offset, font_record.size))
    return rom, document, font


def _run_report(args: argparse.Namespace) -> int:
    """Despacha um subcomando de diagnostico. A ROM so e lida."""
    try:
        _rom, document, font = _load_document(args.rom)
        entries = load_map(args.map) if getattr(args, "map", None) else {}
        if args.command == "stats":
            advances = glyph_advances(font, build_glyphs(font))
            return _report_stats(args, document, advances, entries)
        if args.command == "kanji":
            return _report_kanji(args, document)
        if args.command == "dupes":
            return _report_dupes(args, document, entries)
        return _report_placeholders(args, document)
    except (NdsError, ValueError, OSError) as exc:
        print(str(exc))
        return 1


def _report_stats(
    args: argparse.Namespace,
    document: MsgDocument,
    advances: Dict[str, int],
    entries: Dict[Tuple[int, int], Translation],
) -> int:
    report = stats_report(document, advances, entries)
    out = _resolve_out(args.out, "stats", ".md")
    if out is None:
        print(_stats_json(report) if args.json else _stats_table(report))
        return 0
    if args.json or _suffix(out) == ".json":
        text = _stats_json(report)
    else:
        text = _stats_markdown(report)
    print("stats gravado em %s" % _write_text(text, out))
    return 0


def _report_kanji(args: argparse.Namespace, document: MsgDocument) -> int:
    groups = _parse_groups(args.groups) if args.groups else None
    records = kanji_report(document, args.min, args.contexts, groups)
    out = _resolve_out(args.out, "kanji", ".md")
    if out is None:
        print(_kanji_markdown(records))
        return 0
    suffix = _suffix(out)
    if suffix == ".jsonl":
        text = _jsonl_text(records)
    elif suffix == ".csv":
        text = _kanji_csv(records)
    else:
        text = _kanji_markdown(records)
    print(
        "%d codigos de kanji gravados em %s"
        % (len(records), _write_text(text, out))
    )
    return 0


def _report_dupes(
    args: argparse.Namespace,
    document: MsgDocument,
    entries: Dict[Tuple[int, int], Translation],
) -> int:
    records = find_duplicates(document, entries, args.min)
    out = _resolve_out(args.out, "dupes", ".jsonl")
    if out is None:
        print(_jsonl_text(records))
        return 0
    if _suffix(out) == ".jsonl":
        text = _jsonl_text(records)
    else:
        text = _dupes_markdown(records)
    print("%d clusters gravados em %s" % (len(records), _write_text(text, out)))
    return 0


def _report_placeholders(args: argparse.Namespace, document: MsgDocument) -> int:
    records = find_placeholders(document, args.pattern)
    out = _resolve_out(args.out, "placeholders", ".csv")
    if out is None:
        print(_csv_text(records, ("group", "index", "motivo", "texto")))
    else:
        suffix = _suffix(out)
        if suffix == ".jsonl":
            text = _jsonl_text(records)
        elif suffix == ".md":
            text = _placeholders_markdown(records)
        else:
            text = _csv_text(records, ("group", "index", "motivo", "texto"))
        print(
            "%d strings suspeitas gravadas em %s"
            % (len(records), _write_text(text, out))
        )

    if args.emit_skip is not None:
        dest = _resolve_out(args.emit_skip, "skip", ".jsonl")
        rows = [
            {
                "group": record["group"],
                "index": record["index"],
                "jp": record["texto"],
                "pt": "",
                "status": "skip",
            }
            for record in records
        ]
        print("%d linhas skip gravadas em %s" % (write_rows(rows, dest), dest))
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Entrada do CLI: erro de ROM/mapa vira mensagem, nunca traceback."""
    args = _parse_args(argv)
    try:
        return _dispatch(args)
    except (NdsError, ValueError, OSError) as exc:
        print(str(exc))
        return 1


def _dispatch(args: argparse.Namespace) -> int:
    if args.command == "export":
        _rom, document, _font = _load_document(args.rom)
        known = load_map(args.map) if args.map else {}
        rows = export_source(document, _parse_groups(args.groups), known)
        count = write_rows(rows, args.out)
        print("%d strings exportadas para %s" % (count, args.out))
        return 0

    if args.command in _REPORT_COMMANDS:
        return _run_report(args)

    entries = load_map(args.map)
    _rom, document, font = _load_document(args.rom)
    glyphs = build_glyphs(font)
    if args.command == "check":
        report = apply_translations(
            document, entries, font, glyphs, max_extra_lines=args.max_extra_lines
        )
        for group, index, problems in report.problems:
            print("g%d i%d:" % (group, index))
            for problem in problems:
                print("   " + problem)
        for group, index in report.unknown:
            print("g%d i%d: par inexistente no MSG.PAK" % (group, index))
        print(
            "aprovadas %d, puladas %d, com erro %d, inexistentes %d"
            % (
                len(report.applied),
                len(report.skipped),
                len(report.problems),
                len(report.unknown),
            )
        )
        if args.boxes:
            for group, done, total in coverage(document, report.applied):
                print("  g%02d %3d/%3d" % (group, done, total))
        return 0 if report.ok else 1

    if args.command == "build":
        result, report, _glyphs = build_rom(
            args.rom, args.out, entries, max_extra_lines=args.max_extra_lines
        )
        if result is None:
            for group, index, problems in report.problems:
                print("g%d i%d: %s" % (group, index, "; ".join(problems)))
            for group, index in report.unknown:
                print("g%d i%d: par inexistente no MSG.PAK" % (group, index))
            print("build abortado: corrija as %d strings com erro"
                  % (len(report.problems) + len(report.unknown)))
            return 1
        print("ROM gravada em %s (%d bytes)" % (result.path, result.size))
        print("strings traduzidas: %d" % len(report.applied))
        if result.relocated:
            print(
                "realocados para a area livre a partir de 0x%08X: %s"
                % (result.free_start, ", ".join(result.relocated))
            )
        if result.in_place:
            print("gravados no mesmo offset: %s" % ", ".join(result.in_place))
        if DEFAULT_MENU_FONT in result.replaced:
            print("fonte do menu estendida: %s" % DEFAULT_MENU_FONT)
        return 0

    return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
