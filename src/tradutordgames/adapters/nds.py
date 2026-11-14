# -*- coding: utf-8 -*-
"""Adapter de extracao para ROMs Nintendo DS (Nitro FS + MSG.PAK).

Componente da Fase 7 (adapters multi-engine) do TradutorDGames.

Modo de operacao: SOMENTE LEITURA. A ROM e aberta com ``rb`` e nunca e
alterada. A extracao cobre dois focos de texto:

1. ``dat/MSG.PAK``: arquivo de mensagens com 99 grupos de strings
   codificadas como indices de glifo de 16 bits (u16 LE).
2. ``ARM9.BIN`` (opcional, ``include_arm9=True``): celulas terminadas em
   ``0xFFFF`` com rotulos de UI, nomes de Digimon e titulos de missao.
   A heuristica e conservadora e ainda exige curadoria.

Contrato
--------
- ``detect(game_path)``: True quando ha uma ROM ``.nds`` valida na pasta
  (ou quando o proprio caminho e a ROM), com FNT/FAT dentro dos limites.
- ``extract(game_path)``: iterador de ``TextEntry`` com categorias
  ``nds_msg_*`` e, se habilitado, ``nds_arm9_label``.
- ``metadata(game_path)``: dict diagnostico com titulo, gamecode,
  contagem de arquivos e contagem de strings.

Somente biblioteca padrao. Mensagens em pt-BR sem acento.
"""

import argparse
import csv
import hashlib
import json
import os
import struct
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

from tradutordgames.adapters import EngineAdapter, TextEntry, register_adapter

__all__ = [
    "NdsAdapter",
    "NdsError",
    "NdsRom",
    "NitroFile",
    "MsgString",
    "GLYPHS",
    "MSG_PAK_NAME",
    "decode_codes",
    "find_arm9_labels",
    "parse_msg_pak",
    "write_report",
]

# ---------------------------------------------------------------------------
# Constantes do formato
# ---------------------------------------------------------------------------

MSG_PAK_NAME = "MSG.PAK"
ARM9_NAME = "ARM9.BIN"

# Profundidade maxima para procurar a ROM quando o caminho e uma pasta.
_MAX_DETECT_DEPTH = 2

# Limites de sanidade para nao explodir com arquivo arbitrario.
_MAX_FNT_ENTRIES = 65536
_MAX_DIR_DEPTH = 16
_MAX_MSG_GROUPS = 4096
_MAX_MSG_STRINGS_PER_GROUP = 100000

# Tags de markup observadas no MSG.PAK. Sao preservadas como texto para
# que a traducao nao as perca.
_TAG_BR = 0xFFFD
_TAG_END = 0xFFFE
_TAG_TERM = 0xFFFF


class NdsError(Exception):
    """ROM ou estrutura Nitro FS invalida."""


# ---------------------------------------------------------------------------
# Mapa de glifos (font00.ntt)
# ---------------------------------------------------------------------------

_HIRAGANA = list(
    "あいうえおかきくけこさしすせそたちつてとなにぬねの"
    "はひふへほまみむめもやゆよらりるれろわをん"
)
_HIRAGANA_DAKUTEN = list(
    "がぎぐげござじずぜぞだぢづでどばびぶべぼぱぴぷぺぽ"
)
_HIRAGANA_SMALL = list("ぁぃぅぇぉっゃゅょ")
_KATAKANA = list(
    "アイウエオカキクケコサシスセソタチツテトナニヌネノ"
    "ハヒフヘホマミムメモヤユヨラリルレロワヲン"
)
_KATAKANA_DAKUTEN = list("ガギグゲゴザジズゼゾダヂヅデドバビブベボ")
_KATAKANA_SMALL = list("ァィゥェォッャュョ")


def _build_glyphs() -> Dict[int, str]:
    glyphs: Dict[int, str] = {
        0x00: " ",
        0x0B: "/",
        0x0C: "%",
        0x0D: ":",
        0x10: ".",
        0x11: ",",
        0x12: "、",
        0x13: "。",
        0x14: "？",
        0x15: "(",
        0x16: ")",
        0x17: "+",
        0x18: "-",
        0x19: "=",
        0x1A: "ー",
        0x1B: "〜",
        0x1C: "…",
        0x1D: "「",
        0x1E: "」",
        0x1F: "±",
    }
    for i in range(10):
        glyphs[0x01 + i] = str(i)
    for i in range(26):
        glyphs[0x20 + i] = chr(ord("A") + i)
    for i in range(26):
        glyphs[0x3A + i] = chr(ord("a") + i)
    for i, ch in enumerate(_HIRAGANA):
        glyphs[0x54 + i] = ch
    for i, ch in enumerate(_HIRAGANA_DAKUTEN):
        glyphs[0x82 + i] = ch
    for i, ch in enumerate(_HIRAGANA_SMALL):
        glyphs[0x9B + i] = ch
    for i, ch in enumerate(_KATAKANA):
        glyphs[0xA5 + i] = ch
    glyphs[0xD3] = "ヴ"
    for i, ch in enumerate(_KATAKANA_DAKUTEN):
        glyphs[0xD4 + i] = ch
    for i, ch in enumerate("パピプペポ"):
        glyphs[0xE8 + i] = ch
    for i, ch in enumerate(_KATAKANA_SMALL):
        glyphs[0xED + i] = ch
    return glyphs


# Codigos 0xF6..0x13B sao kanji raros cuja identidade ainda nao foi
# fechada. Ficam como placeholder para nao inventar caractere.
GLYPHS: Dict[int, str] = _build_glyphs()

_SPECIAL_TEXT = {
    _TAG_BR: "{BR}",
    _TAG_END: "{END}",
    _TAG_TERM: "{TERM}",
}


def decode_codes(
    codes: Sequence[int],
    glyphs: Optional[Dict[int, str]] = None,
) -> str:
    """Decodifica uma sequencia de codigos u16 em texto.

    Codigos de glifo conhecidos viram caracteres; tags de markup viram
    tokens estaveis (``{BR}``, ``{END}``, ``{TERM}``, ``{0xFFE9}``...).
    Kanji ainda nao identificados e codigos desconhecidos viram
    ``{0xXXXX}`` para preservar o valor cru.

    ``glyphs`` permite passar um mapa estendido (por exemplo o mapa com
    os acentos PT-BR gravados por ``nds_write.accent_glyphs``).
    """
    table = GLYPHS if glyphs is None else glyphs
    out = []
    for code in codes:
        if code in _SPECIAL_TEXT:
            out.append(_SPECIAL_TEXT[code])
        elif code in table:
            out.append(table[code])
        else:
            out.append("{0x%04X}" % code)
    return "".join(out)


def _unmapped_codes(codes: Sequence[int]) -> List[str]:
    return sorted(
        {"0x%04X" % code for code in codes if code not in GLYPHS}
    )


def _has_japanese(codes: Sequence[int]) -> bool:
    return any(0x54 <= code <= 0x13B for code in codes)


def _plausible_arm9_label(codes: Sequence[int]) -> bool:
    """Filtra sequencias que parecem tabela binaria, nao texto."""
    if 0x0E in codes or 0x0F in codes:
        return False
    non_space = sum(1 for code in codes if code != 0)
    japanese = sum(1 for code in codes if 0x54 <= code <= 0x13B)
    if non_space == 0 or japanese * 10 < non_space * 3:
        return False
    most_common = Counter(codes).most_common(1)[0][1]
    if most_common > 3 and most_common * 2 > len(codes):
        return False
    return True


# ---------------------------------------------------------------------------
# Nitro FS
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NitroFile:
    """Arquivo nomeado dentro do Nitro FS."""

    path: str
    file_id: int
    offset: int
    size: int


@dataclass(frozen=True)
class MsgString:
    """String de um grupo do MSG.PAK."""

    group: int
    index: int
    pak_offset: int
    rom_offset: int
    codes: Tuple[int, ...]
    terminator: Optional[int] = None
    raw_code_count: int = 0


@dataclass
class NdsRom:
    """Leitor somente-leitura de uma ROM Nintendo DS."""

    path: Path
    size: int
    header: bytes
    title: str
    gamecode: str
    arm9_offset: int
    arm9_entry: int
    arm9_ram: int
    arm9_size: int
    fnt_offset: int
    fnt_size: int
    fat_offset: int
    fat_size: int
    fat_entries: List[Tuple[int, int]] = field(default_factory=list)
    fat_end_offsets: bool = False
    files: Dict[str, NitroFile] = field(default_factory=dict)
    duplicate_paths: List[str] = field(default_factory=list)
    truncated_files: List[str] = field(default_factory=list)

    @classmethod
    def load(cls, rom_path: str) -> "NdsRom":
        path = Path(rom_path)
        if not path.is_file():
            raise NdsError("ROM nao encontrada: %s" % path)
        size = path.stat().st_size
        try:
            with open(path, "rb") as handle:
                header = handle.read(0x200)
                if len(header) < 0x200:
                    raise NdsError("cabecalho NDS truncado")
                (
                    arm9_offset,
                    arm9_entry,
                    arm9_ram,
                    arm9_size,
                    _arm7_offset,
                    _arm7_entry,
                    _arm7_ram,
                    _arm7_size,
                ) = struct.unpack_from("<8I", header, 0x20)
                fnt_offset, fnt_size, fat_offset, fat_size = struct.unpack_from(
                    "<4I", header, 0x40
                )
                cls._validate_ranges(
                    size,
                    arm9_offset,
                    arm9_size,
                    fnt_offset,
                    fnt_size,
                    fat_offset,
                    fat_size,
                )
                handle.seek(fnt_offset)
                fnt = handle.read(fnt_size)
                handle.seek(fat_offset)
                fat = handle.read(fat_size)
        except OSError as exc:
            raise NdsError("falha ao ler a ROM: %s" % exc) from exc

        if fat_size % 8:
            raise NdsError("tabela FAT com tamanho invalido")
        fat_entries = [
            struct.unpack_from("<II", fat, i * 8)
            for i in range(fat_size // 8)
        ]
        # Algumas ROMs (como este Sunburst) gravam na FAT o offset final
        # do arquivo, nao o tamanho. Detecta pelo conjunto: se todas as
        # entradas tem segundo campo >= offset, e modo "end offset".
        fat_end_offsets = bool(fat_entries) and all(
            (raw_size & 0x7FFFFFFF) >= offset
            for offset, raw_size in fat_entries
        )
        rom = cls(
            path=path,
            size=size,
            header=header,
            title=header[0:12].decode("ascii", "replace").rstrip("\x00 "),
            gamecode=header[0x0C:0x10].decode("ascii", "replace"),
            arm9_offset=arm9_offset,
            arm9_entry=arm9_entry,
            arm9_ram=arm9_ram,
            arm9_size=arm9_size,
            fnt_offset=fnt_offset,
            fnt_size=fnt_size,
            fat_offset=fat_offset,
            fat_size=fat_size,
            fat_entries=fat_entries,
            fat_end_offsets=fat_end_offsets,
        )
        rom._parse_fnt(fnt)
        return rom

    @staticmethod
    def _validate_ranges(
        size: int,
        arm9_offset: int,
        arm9_size: int,
        fnt_offset: int,
        fnt_size: int,
        fat_offset: int,
        fat_size: int,
    ) -> None:
        for name, offset, length in (
            ("ARM9", arm9_offset, arm9_size),
            ("FNT", fnt_offset, fnt_size),
            ("FAT", fat_offset, fat_size),
        ):
            if offset <= 0 or length <= 0:
                raise NdsError("intervalo %s vazio ou invalido" % name)
            if offset + length > size:
                raise NdsError("intervalo %s fora da ROM" % name)

    def _parse_fnt(self, fnt: bytes) -> None:
        if len(fnt) < 8:
            raise NdsError("FNT truncada")
        main_bytes = struct.unpack_from("<H", fnt, 6)[0] * 8
        if main_bytes < 8 or main_bytes > len(fnt):
            raise NdsError("tamanho da tabela principal FNT invalido")
        root_offset = main_bytes
        root_first_id = struct.unpack_from("<H", fnt, 4)[0]
        entry_count = main_bytes // 8 - 1
        if entry_count > _MAX_FNT_ENTRIES:
            raise NdsError("FNT com diretorios demais")

        # dir_id -> (offset da tabela, primeiro file_id do diretorio)
        directories: Dict[int, Tuple[int, int]] = {
            0xF000: (root_offset, root_first_id)
        }
        for index in range(entry_count):
            offset, first_id, _parent = struct.unpack_from(
                "<IHH", fnt, 8 + index * 8
            )
            if offset >= len(fnt):
                raise NdsError("diretorio FNT fora da tabela")
            directories[0xF001 + index] = (offset, first_id)

        visited = set()

        def walk(
            dir_id: int,
            table_offset: int,
            prefix: str,
            file_id: int,
            depth: int,
        ) -> None:
            if depth > _MAX_DIR_DEPTH:
                raise NdsError("FNT com profundidade excessiva")
            if dir_id in visited:
                raise NdsError("FNT com diretorio ciclico")
            visited.add(dir_id)

            pos = table_offset
            while pos < len(fnt):
                kind = fnt[pos]
                pos += 1
                if kind == 0:
                    return
                is_dir = bool(kind & 0x80)
                name_len = kind & 0x7F
                if name_len == 0 or pos + name_len > len(fnt):
                    raise NdsError("entrada FNT truncada")
                raw_name = fnt[pos:pos + name_len]
                pos += name_len
                name = raw_name.decode("ascii", "replace")
                if not name or "/" in name or "\\" in name or name in (".", ".."):
                    raise NdsError("nome de arquivo FNT invalido: %r" % name)
                if is_dir:
                    if pos + 2 > len(fnt):
                        raise NdsError("diretorio FNT truncado")
                    child_id = struct.unpack_from("<H", fnt, pos)[0]
                    pos += 2
                    child = directories.get(child_id)
                    if child is None:
                        raise NdsError("diretorio FNT sem entrada principal")
                    walk(
                        child_id,
                        child[0],
                        prefix + name + "/",
                        child[1],
                        depth + 1,
                    )
                else:
                    if file_id >= len(self.fat_entries):
                        raise NdsError("file_id FNT fora da FAT")
                    fat_offset, fat_raw = self.fat_entries[file_id]
                    fat_value = fat_raw & 0x7FFFFFFF
                    if self.fat_end_offsets and fat_value >= fat_offset:
                        declared_size = fat_value - fat_offset
                    else:
                        declared_size = fat_value
                    available = (
                        max(0, self.size - fat_offset)
                        if fat_offset <= self.size
                        else 0
                    )
                    record_size = min(declared_size, available)
                    if record_size != declared_size:
                        self.truncated_files.append(prefix + name)
                    record = NitroFile(
                        path=prefix + name,
                        file_id=file_id,
                        offset=fat_offset,
                        size=record_size,
                    )
                    if record.path in self.files:
                        self.duplicate_paths.append(record.path)
                    else:
                        self.files[record.path] = record
                    file_id += 1

        walk(0xF000, root_offset, "", root_first_id, 0)

    def read(self, offset: int, size: int) -> bytes:
        """Le um intervalo da ROM (somente leitura)."""
        if offset < 0 or size < 0 or offset + size > self.size:
            raise NdsError("leitura fora da ROM")
        with open(self.path, "rb") as handle:
            handle.seek(offset)
            data = handle.read(size)
        if len(data) != size:
            raise NdsError("leitura incompleta da ROM")
        return data

    def find_file(self, name: str) -> Optional[NitroFile]:
        """Busca um arquivo por caminho completo ou por basename."""
        direct = self.files.get(name)
        if direct is not None:
            return direct
        target = name.lower()
        for path, record in self.files.items():
            if path.lower() == target or path.rsplit("/", 1)[-1].lower() == target:
                return record
        return None

    def read_file(self, name: str) -> Optional[bytes]:
        record = self.find_file(name)
        if record is None:
            return None
        return self.read(record.offset, record.size)

    def read_arm9(self) -> bytes:
        return self.read(self.arm9_offset, self.arm9_size)


# ---------------------------------------------------------------------------
# MSG.PAK
# ---------------------------------------------------------------------------


def parse_msg_pak(data: bytes, base_offset: int = 0) -> List[List[MsgString]]:
    """Interpreta o MSG.PAK e devolve grupos de ``MsgString``.

    Layout observado:
    - ``u32 count`` no inicio;
    - ``count`` entradas de 8 bytes ``(u32 offset_relativo, u32 tamanho)``;
      o bit 31 do tamanho e um flag sem efeito no tamanho real;
    - cada grupo comeca com uma tabela de ``u32`` offsets relativos ao
      grupo; ``count_strings = primeiro_offset / 4``;
    - cada string vai do seu offset ate o proximo (ou fim do grupo), em
      u16 LE, com terminador opcional ``0xFFFF``/``0xFFFE``.
    """
    if len(data) < 4:
        raise NdsError("MSG.PAK truncado")
    group_count = struct.unpack_from("<I", data, 0)[0]
    if group_count == 0 or group_count > _MAX_MSG_GROUPS:
        raise NdsError("quantidade de grupos MSG.PAK invalida")
    if 4 + group_count * 8 > len(data):
        raise NdsError("tabela de grupos MSG.PAK truncada")

    groups: List[List[MsgString]] = []
    for group in range(group_count):
        rel_offset, raw_size = struct.unpack_from("<II", data, 4 + group * 8)
        size = raw_size & 0x7FFFFFFF
        if size == 0:
            groups.append([])
            continue
        if size % 2 or rel_offset + size > len(data):
            raise NdsError("grupo %d do MSG.PAK fora dos limites" % group)
        group_data = data[rel_offset:rel_offset + size]
        if len(group_data) < 4:
            raise NdsError("grupo %d do MSG.PAK truncado" % group)
        first = struct.unpack_from("<I", group_data, 0)[0]
        if first < 4 or first % 4 or first > size:
            raise NdsError("tabela de strings invalida no grupo %d" % group)
        count = first // 4
        if count > _MAX_MSG_STRINGS_PER_GROUP:
            raise NdsError("strings demais no grupo %d" % group)
        offsets = struct.unpack_from("<%dI" % count, group_data, 0)
        if count and offsets[0] != first:
            raise NdsError("primeiro offset inconsistente no grupo %d" % group)
        items: List[MsgString] = []
        previous = first
        for index, start in enumerate(offsets):
            if start < first or start < previous or start >= size:
                raise NdsError(
                    "offset de string invalido no grupo %d" % group
                )
            previous = start
            end = offsets[index + 1] if index + 1 < count else size
            if end < start or (end - start) % 2:
                raise NdsError("string desalinhada no grupo %d" % group)
            codes = list(
                struct.unpack_from("<%dH" % ((end - start) // 2), group_data, start)
            )
            raw_code_count = len(codes)
            terminator: Optional[int] = None
            while codes and codes[-1] in (_TAG_END, _TAG_TERM):
                terminator = codes.pop()
            items.append(
                MsgString(
                    group=group,
                    index=index,
                    pak_offset=rel_offset + start,
                    rom_offset=base_offset + rel_offset + start,
                    codes=tuple(codes),
                    terminator=terminator,
                    raw_code_count=raw_code_count,
                )
            )
        groups.append(items)
    return groups


# ---------------------------------------------------------------------------
# ARM9: celulas terminadas em 0xFFFF
# ---------------------------------------------------------------------------


def _adjacency_ratio(cluster: Sequence[Tuple[int, Tuple[int, ...]]]) -> float:
    """Fracao de pares de celulas de texto encostadas uma na outra.

    No ARM9 as strings de uma mesma tabela ficam gravadas lado a lado:
    a proxima comeca exatamente depois do terminador da anterior. Em
    tabelas binarias que por acaso caem na faixa de codigos de glifo, os
    "acertos" aparecem espalhados, com buracos entre eles. Logo, cluster
    com razao alta e texto de verdade; razao baixa e ruido.
    """
    if len(cluster) < 2:
        return 1.0
    adjacent = 0
    for current, following in zip(cluster, cluster[1:]):
        expected = current[0] + 2 * (len(current[1]) + 1)
        if following[0] == expected:
            adjacent += 1
    return adjacent / (len(cluster) - 1)


def find_arm9_labels(
    arm9: bytes,
    min_length: int = 4,
    max_length: int = 256,
    min_cluster_runs: int = 10,
    cluster_gap: int = 0x2000,
    min_adjacency: float = 0.5,
) -> List[Tuple[int, Tuple[int, ...]]]:
    """Encontra celulas de texto no ARM9 terminadas em ``0xFFFF``.

    Heuristica conservadora: codigos de glifo (0x0000..0x013B), pelo menos
    um caractere japones, tamanho minimo e ausencia de padroes de tabela
    binaria. Depois agrupa por proximidade e descarta regioes esparsas
    (ruido binario) e clusters onde o texto nao esta empacotado lado a
    lado. Ainda assim o resultado e candidato, nao verdade absoluta.
    """
    if len(arm9) < 2:
        return []
    words = struct.unpack_from("<%dH" % (len(arm9) // 2), arm9)
    candidates: List[Tuple[int, Tuple[int, ...]]] = []
    current: List[int] = []
    start_word = 0

    for word_index, word in enumerate(words):
        if word == _TAG_TERM:
            if (
                min_length <= len(current) <= max_length
                and _has_japanese(current)
                and _plausible_arm9_label(current)
            ):
                candidates.append((start_word * 2, tuple(current)))
            current = []
            continue
        if word <= 0x13B:
            if not current:
                start_word = word_index
            current.append(word)
        else:
            current = []

    if not candidates:
        return []

    clusters: List[List[Tuple[int, Tuple[int, ...]]]] = []
    bucket = [candidates[0]]
    previous = candidates[0][0]
    for item in candidates[1:]:
        if item[0] - previous <= cluster_gap:
            bucket.append(item)
        else:
            clusters.append(bucket)
            bucket = [item]
        previous = item[0]
    clusters.append(bucket)

    kept: List[Tuple[int, Tuple[int, ...]]] = []
    for cluster in clusters:
        if len(cluster) < min_cluster_runs:
            continue
        if _adjacency_ratio(cluster) < min_adjacency:
            continue
        kept.extend(cluster)
    return kept


# ---------------------------------------------------------------------------
# Categorias
# ---------------------------------------------------------------------------


def _msg_category(group: int) -> str:
    if group == 0:
        return "nds_msg_battle"
    if 1 <= group <= 8:
        return "nds_msg_quiz"
    if 9 <= group <= 20:
        return "nds_msg_item"
    if group == 21:
        return "nds_msg_credits"
    if 22 <= group <= 24:
        return "nds_msg_tutorial"
    if 25 <= group <= 28:
        return "nds_msg_tournament"
    if 29 <= group <= 38:
        return "nds_msg_encyclopedia"
    if 39 <= group <= 85:
        return "nds_msg_dialogue"
    return "nds_msg_empty"


# ---------------------------------------------------------------------------
# Localizacao da ROM
# ---------------------------------------------------------------------------


def _find_rom(game_path: str, max_depth: int = _MAX_DETECT_DEPTH) -> Optional[Path]:
    """Aceita um arquivo .nds ou procura a primeira ROM na pasta."""
    path = Path(game_path)
    if path.is_file():
        return path if path.suffix.lower() == ".nds" else None
    if not path.is_dir():
        return None

    candidates: List[Path] = []
    root_depth = len(path.parts)
    for current, dirs, files in os.walk(path):
        depth = len(Path(current).parts) - root_depth
        if depth >= max_depth:
            dirs.clear()
        for name in files:
            if name.lower().endswith(".nds"):
                candidates.append(Path(current) / name)
    if not candidates:
        return None
    candidates.sort(key=lambda item: (len(item.parts), item.name.lower()))
    return candidates[0]


# ---------------------------------------------------------------------------
# Adapter
# ---------------------------------------------------------------------------


class NdsAdapter(EngineAdapter):
    """Adapter para ROMs Nintendo DS com Nitro FS."""

    def __init__(self, include_arm9: bool = False):
        self.include_arm9 = include_arm9

    def detect(self, game_path: str) -> bool:
        rom_path = _find_rom(game_path)
        if rom_path is None:
            return False
        try:
            NdsRom.load(str(rom_path))
        except (NdsError, OSError, struct.error):
            return False
        return True

    def extract(self, game_path: str) -> Iterator[TextEntry]:
        rom_path = _find_rom(game_path)
        if rom_path is None:
            return
        rom = NdsRom.load(str(rom_path))
        yield from self._extract_msg_pak(rom)
        if self.include_arm9:
            yield from self._extract_arm9(rom)

    def metadata(self, game_path: str) -> dict:
        rom_path = _find_rom(game_path)
        if rom_path is None:
            return {"engine": "nds"}
        rom = NdsRom.load(str(rom_path))
        data = {
            "engine": "nds",
            "rom": rom.path.name,
            "title": rom.title,
            "gamecode": rom.gamecode,
            "rom_size": rom.size,
            "file_count": len(rom.files),
            "truncated_files": rom.truncated_files,
            "fat_end_offsets": rom.fat_end_offsets,
            "arm9_offset": rom.arm9_offset,
            "arm9_size": rom.arm9_size,
            "msg_pak": None,
            "include_arm9": self.include_arm9,
        }
        msg_file = rom.find_file(MSG_PAK_NAME)
        if msg_file is not None:
            groups = parse_msg_pak(
                rom.read_file(MSG_PAK_NAME) or b"", msg_file.offset
            )
            strings = [item for group in groups for item in group]
            non_empty = [item for item in strings if item.codes]
            sources = {decode_codes(item.codes) for item in non_empty}
            data["msg_pak"] = {
                "path": msg_file.path,
                "offset": msg_file.offset,
                "size": msg_file.size,
                "groups": len(groups),
                "groups_with_text": sum(1 for group in groups if group),
                "strings": len(strings),
                "non_empty_strings": len(non_empty),
                "unique_texts": len(sources),
                "empty_strings": len(strings) - len(non_empty),
            }
        return data

    # ------------------------------------------------------------------
    # MSG.PAK

    def _extract_msg_pak(self, rom: NdsRom) -> Iterator[TextEntry]:
        msg_file = rom.find_file(MSG_PAK_NAME)
        if msg_file is None:
            return
        data = rom.read(msg_file.offset, msg_file.size)
        groups = parse_msg_pak(data, msg_file.offset)
        for group_index, items in enumerate(groups):
            category = _msg_category(group_index)
            for item in items:
                if not item.codes:
                    continue
                source = decode_codes(item.codes)
                yield TextEntry(
                    file=msg_file.path,
                    line=item.rom_offset,
                    source=source,
                    source_key="nds.msg.g%03d.i%05d" % (
                        item.group, item.index
                    ),
                    category=category,
                    context={
                        "engine": "nds",
                        "container": msg_file.path,
                        "group": item.group,
                        "index": item.index,
                        "pak_offset": item.pak_offset,
                        "rom_offset": item.rom_offset,
                        "terminator": item.terminator,
                        "raw_code_count": item.raw_code_count,
                        "unmapped_codes": _unmapped_codes(item.codes),
                    },
                )

    # ------------------------------------------------------------------
    # ARM9

    def _extract_arm9(self, rom: NdsRom) -> Iterator[TextEntry]:
        arm9 = rom.read_arm9()
        for offset, codes in find_arm9_labels(arm9):
            if not codes:
                continue
            yield TextEntry(
                file=ARM9_NAME,
                line=rom.arm9_offset + offset,
                source=decode_codes(codes),
                source_key="nds.arm9.%08X" % offset,
                category="nds_arm9_label",
                context={
                    "engine": "nds",
                    "container": ARM9_NAME,
                    "arm9_offset": offset,
                    "rom_offset": rom.arm9_offset + offset,
                    "raw_code_count": len(codes),
                    "unmapped_codes": _unmapped_codes(codes),
                    "heuristic": "arm9_ffff_cells",
                },
            )


# Registra o adapter automaticamente ao importar o modulo.
register_adapter("nds", NdsAdapter())


# ---------------------------------------------------------------------------
# Relatorio auditavel
# ---------------------------------------------------------------------------

REPORT_CSV = "nds_scan.csv"
REPORT_JSONL = "nds_scan.jsonl"
REPORT_SUMMARY = "nds_scan.summary.md"
REPORT_MANIFEST = "nds_scan.manifest.json"


def _check_destination(rom_path: Path, output_dir: Path) -> None:
    rom_dir = rom_path.parent.resolve()
    destination = output_dir.resolve()
    if (
        destination == rom_dir
        or destination.is_relative_to(rom_dir)
        or rom_dir.is_relative_to(destination)
    ):
        raise NdsError(
            "o destino do relatorio deve ficar fora da pasta da ROM"
        )


def _sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _entry_row(entry: TextEntry) -> dict:
    details = []
    for key, value in entry.context.items():
        if key not in ("group", "index", "rom_offset", "terminator"):
            continue
        if key == "terminator" and isinstance(value, int):
            value = "0x%04X" % value
        details.append("%s=%s" % (key, value))
    return {
        "item_id": entry.source_key,
        "status": "needs_review",
        "file": entry.file,
        "line": entry.line,
        "source_key": entry.source_key,
        "source": entry.source,
        "translated": "",
        "notes": "category=%s; %s" % (entry.category, "; ".join(details)),
        "category": entry.category,
        "context": entry.context,
    }


def write_report(
    rom_path: str,
    output_dir: str,
    include_arm9: bool = False,
    force: bool = False,
) -> dict:
    """Gera o trio csv/jsonl/md + manifest a partir da ROM (somente leitura)."""
    rom = Path(rom_path)
    if not rom.is_file():
        raise NdsError("ROM nao encontrada: %s" % rom)
    destination = Path(output_dir)
    _check_destination(rom, destination)

    if destination.exists():
        if not destination.is_dir():
            raise NdsError("o destino existe e nao e uma pasta")
        if any(destination.iterdir()) and not force:
            raise NdsError(
                "o destino ja existe e nao esta vazio; "
                "use --force para sobrescrever"
            )
    destination.mkdir(parents=True, exist_ok=True)

    adapter = NdsAdapter(include_arm9=include_arm9)
    entries = list(adapter.extract(str(rom)))
    meta = adapter.metadata(str(rom))

    csv_path = destination / REPORT_CSV
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as handle:
        fieldnames = [
            "item_id",
            "status",
            "file",
            "line",
            "source_key",
            "source",
            "translated",
            "notes",
        ]
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for entry in entries:
            row = _entry_row(entry)
            writer.writerow({key: row[key] for key in fieldnames})

    jsonl_path = destination / REPORT_JSONL
    with open(jsonl_path, "w", encoding="utf-8") as handle:
        for entry in entries:
            row = _entry_row(entry)
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    by_category: Dict[str, int] = {}
    by_group: Dict[int, int] = {}
    for entry in entries:
        by_category[entry.category] = by_category.get(entry.category, 0) + 1
        group = entry.context.get("group")
        if isinstance(group, int):
            by_group[group] = by_group.get(group, 0) + 1

    unique_sources = len({entry.source for entry in entries})
    summary_path = destination / REPORT_SUMMARY
    summary_path.write_text(
        _build_summary(
            rom=rom,
            meta=meta,
            entries=entries,
            by_category=by_category,
            by_group=by_group,
            unique_sources=unique_sources,
            include_arm9=include_arm9,
        ),
        encoding="utf-8",
    )

    manifest = {
        "engine": "nds",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "rom": str(rom.resolve()),
        "rom_sha256": _sha256(rom),
        "rom_size": rom.stat().st_size,
        "read_only": True,
        "title": meta.get("title"),
        "gamecode": meta.get("gamecode"),
        "file_count": meta.get("file_count"),
        "fat_end_offsets": meta.get("fat_end_offsets"),
        "truncated_files": meta.get("truncated_files"),
        "msg_pak": meta.get("msg_pak"),
        "include_arm9": include_arm9,
        "entries": len(entries),
        "unique_sources": unique_sources,
        "by_category": dict(sorted(by_category.items())),
        "outputs": {
            "csv": csv_path.name,
            "jsonl": jsonl_path.name,
            "summary": summary_path.name,
        },
    }
    (destination / REPORT_MANIFEST).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def _build_summary(
    rom: Path,
    meta: dict,
    entries: List[TextEntry],
    by_category: Dict[str, int],
    by_group: Dict[int, int],
    unique_sources: int,
    include_arm9: bool,
) -> str:
    msg = meta.get("msg_pak") or {}
    lines = [
        "# Relatorio NDS - %s" % rom.stem,
        "",
        "- Engine: nds",
        "- ROM: `%s`" % rom.name,
        "- Titulo interno: `%s`" % meta.get("title", ""),
        "- Gamecode: `%s`" % meta.get("gamecode", ""),
        "- Arquivos nomeados no Nitro FS: %s" % meta.get("file_count", 0),
        "- FAT grava offset final (nao tamanho): %s"
        % ("sim" if meta.get("fat_end_offsets") else "nao"),
        "- Arquivos truncados na leitura: %s"
        % len(meta.get("truncated_files") or []),
        "- Entradas exportadas: %d" % len(entries),
        "- Textos unicos: %d" % unique_sources,
        "- ARM9 incluido: %s" % ("sim" if include_arm9 else "nao"),
        "",
        "## MSG.PAK",
        "",
        "- Caminho: `%s`" % msg.get("path", MSG_PAK_NAME),
        "- Offset na ROM: 0x%X" % msg.get("offset", 0),
        "- Tamanho: %d bytes" % msg.get("size", 0),
        "- Grupos: %s" % msg.get("groups", 0),
        "- Strings: %s (vazias: %s)" % (
            msg.get("strings", 0), msg.get("empty_strings", 0)
        ),
        "- Textos unicos no MSG.PAK: %s" % msg.get("unique_texts", 0),
        "",
        "## Categorias",
        "",
    ]
    for category, count in sorted(by_category.items()):
        lines.append("- `%s`: %d" % (category, count))
    lines.extend(["", "## Grupos com mais entradas", ""])
    for group, count in sorted(by_group.items(), key=lambda item: -item[1])[:10]:
        lines.append("- grupo %02d: %d" % (group, count))
    lines.extend(["", "## Amostras", ""])
    for entry in entries[:5]:
        lines.append(
            "- `%s` (linha %d): `%s`"
            % (entry.source_key, entry.line, entry.source.replace("\n", "\\n"))
        )
    lines.extend(
        [
            "",
            "## Pendencias conhecidas",
            "",
            "- Kanji raros (codigos 0xF6..0x13B) ainda estao como `{0xXXXX}`;",
            "  a identidade sera fechada na fase de traducao.",
            "- Codigo 0xA4 e a diferenca entre 0x13 (`。`) e possivel `！`",
            "  continuam ambiguos; o codigo cru fica no JSONL.",
            "- Rotulos do ARM9 sao candidatos heuristicos e precisam de",
            "  curadoria antes de entrar na traducao em escala.",
            "- Nenhum arquivo da ROM foi alterado; este relatorio e read-only.",
            "",
        ]
    )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extrai textos de uma ROM Nintendo DS (somente leitura)."
    )
    parser.add_argument("--rom", required=True, help="arquivo .nds ou pasta")
    parser.add_argument("--out", required=True, help="pasta do relatorio")
    parser.add_argument(
        "--arm9", action="store_true", help="inclui rotulos heuristicos do ARM9"
    )
    parser.add_argument(
        "--force", action="store_true", help="sobrescreve destino nao vazio"
    )
    args = parser.parse_args(argv)

    rom_path = _find_rom(args.rom)
    if rom_path is None:
        print(
            "erro: nenhuma ROM .nds encontrada em %s" % args.rom,
            file=sys.stderr,
        )
        return 2
    try:
        manifest = write_report(
            str(rom_path),
            args.out,
            include_arm9=args.arm9,
            force=args.force,
        )
    except NdsError as exc:
        print("erro: %s" % exc, file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "rom": manifest["rom"],
                "entries": manifest["entries"],
                "unique_sources": manifest["unique_sources"],
                "by_category": manifest["by_category"],
                "out": str(Path(args.out).resolve()),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
