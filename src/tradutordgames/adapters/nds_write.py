# -*- coding: utf-8 -*-
"""Escrita para ROMs Nintendo DS: fonte ``.ntt``, ``MSG.PAK`` e repack.

Componente da Fase 2 do plano do Digimon Story Sunburst. O modulo ``nds``
permanece somente leitura; este aqui concentra o caminho de escrita e o
repack do Nitro FS. Nada aqui toca a ROM original: o destino e sempre um
arquivo novo (por exemplo dentro de ``build/``).

Formatos confirmados na ROM alvo
-------------------------------

``dat/font/font00.ntt`` (31.688 B)::

    u32   tamanho do arquivo menos 4
    u16   largura do glifo (8)
    u16   altura do glifo (16)
    N x 66 bytes, com N = 480 (codigos 0x000..0x1DF):
        u8   avanco horizontal em pixels (inclusive espaco = 4)
        u8   reservado (zero)
        64 B bitmap 8x16 em 4 bpp, 4 bytes por linha,
             nibble baixo = pixel mais a esquerda,
             valores 0, 1 e 2 (2 = traco cheio, 1 = antialias)

``MSG.PAK``::

    u32   quantidade de grupos (99)
    99 x (u32 offset relativo, u32 tamanho | bit 31 sempre setado)
    cada grupo: tabela de u32 offsets internos (count = offset[0] / 4),
    seguida das strings em u16 LE. O grupo seguinte comeca alinhado em 4,
    entao alguns grupos tem 2 bytes de folga depois do tamanho declarado.

Contrato
--------
- ``NttFont.parse(data).build() == data`` (round-trip byte-exato).
- ``MsgDocument.parse(data).build() == data`` (round-trip byte-exato).
- ``repack_rom`` gera uma copia nova da ROM e nao altera a origem.
- Biblioteca padrao apenas. Mensagens em pt-BR sem acento.
"""

import argparse
import bisect
import struct
import sys
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from tradutordgames.adapters.nds import (
    GLYPHS,
    MSG_PAK_NAME,
    MsgString,
    NdsError,
    NdsRom,
    NitroFile,
    decode_codes,
    parse_msg_pak,
)

__all__ = [
    "ACCENTED_CHARS",
    "ACCENT_BASE_CODE",
    "EXTENDED_GLYPH_COUNT",
    "EXTRA_BASE_CODE",
    "EXTRA_GLYPHS",
    "NTT_GLYPH_SIZE",
    "NTT_HEADER_SIZE",
    "MsgDocument",
    "NttFont",
    "NttGlyph",
    "RomRepack",
    "accent_glyphs",
    "build_glyphs",
    "encode_text",
    "extend_font",
    "extra_glyphs",
    "main",
    "repack_rom",
]

# ---------------------------------------------------------------------------
# Fonte .ntt
# ---------------------------------------------------------------------------

NTT_HEADER_SIZE = 8
NTT_GLYPH_SIZE = 66
NTT_BITMAP_SIZE = 64
NTT_GLYPH_WIDTH = 8
NTT_GLYPH_HEIGHT = 16
NTT_BYTES_PER_ROW = 4

#: Codigos 0x13C..0x1DF guardam, na ROM original, o mesmo glifo de
#: preenchimento e nunca aparecem no MSG.PAK. Sao os slots livres usados
#: para os acentos PT-BR.
ACCENT_BASE_CODE = 0x13C


@dataclass
class NttGlyph:
    """Um glifo 8x16 4bpp da fonte."""

    advance: int
    reserved: int
    bitmap: bytes

    def pixel(self, x: int, y: int) -> int:
        byte = self.bitmap[y * NTT_BYTES_PER_ROW + x // 2]
        return (byte & 0x0F) if x % 2 == 0 else (byte >> 4)


@dataclass
class NttFont:
    """Fonte ``.ntt``: cabecalho de 8 bytes e N glifos de 66 bytes."""

    width: int
    height: int
    glyphs: List[NttGlyph] = field(default_factory=list)

    @classmethod
    def parse(cls, data: bytes) -> "NttFont":
        if len(data) < NTT_HEADER_SIZE:
            raise NdsError("fonte .ntt truncada")
        _size, width, height = struct.unpack_from("<IHH", data, 0)
        body = len(data) - NTT_HEADER_SIZE
        if width <= 0 or height <= 0:
            raise NdsError("cabecalho .ntt invalido")
        if width != NTT_GLYPH_WIDTH or height != NTT_GLYPH_HEIGHT:
            raise NdsError(
                "fonte .ntt %dx%d nao suportada (esperado 8x16)"
                % (width, height)
            )
        if body % NTT_GLYPH_SIZE:
            raise NdsError("corpo da fonte .ntt desalinhado")
        glyphs: List[NttGlyph] = []
        for index in range(body // NTT_GLYPH_SIZE):
            offset = NTT_HEADER_SIZE + index * NTT_GLYPH_SIZE
            advance = data[offset]
            reserved = data[offset + 1]
            bitmap = data[offset + 2:offset + NTT_GLYPH_SIZE]
            if len(bitmap) != NTT_BITMAP_SIZE:
                raise NdsError("glifo %d truncado na fonte .ntt" % index)
            glyphs.append(
                NttGlyph(advance=advance, reserved=reserved, bitmap=bitmap)
            )
        return cls(width=width, height=height, glyphs=glyphs)

    def __len__(self) -> int:
        return len(self.glyphs)

    def build(self) -> bytes:
        total = NTT_HEADER_SIZE + len(self.glyphs) * NTT_GLYPH_SIZE
        out = bytearray(struct.pack("<IHH", total - 4, self.width, self.height))
        for glyph in self.glyphs:
            if len(glyph.bitmap) != NTT_BITMAP_SIZE:
                raise NdsError("bitmap de glifo com tamanho invalido")
            if not 0 <= glyph.advance <= 0xFF:
                raise NdsError("avanco de glifo fora da faixa")
            out.append(glyph.advance)
            out.append(glyph.reserved & 0xFF)
            out += glyph.bitmap
        return bytes(out)

    def glyph(self, code: int) -> NttGlyph:
        if not 0 <= code < len(self.glyphs):
            raise NdsError("codigo de glifo fora da fonte: 0x%04X" % code)
        return self.glyphs[code]

    def set_glyph(self, code: int, advance: int, bitmap: bytes) -> None:
        if len(bitmap) != NTT_BITMAP_SIZE:
            raise NdsError("bitmap precisa de 64 bytes")
        glyph = self.glyph(code)
        glyph.advance = advance
        glyph.bitmap = bytes(bitmap)

    def ink_bounds(self, code: int) -> Tuple[int, int, int, int]:
        """Retorna ``(x0, x1, y0, y1)`` com a tinta do glifo.

        Quando o glifo e vazio devolve ``(0, -1, 0, -1)``.
        """
        glyph = self.glyph(code)
        xs: List[int] = []
        ys: List[int] = []
        for y in range(self.height):
            for x in range(self.width):
                if glyph.pixel(x, y):
                    xs.append(x)
                    ys.append(y)
        if not xs:
            return (0, -1, 0, -1)
        return (min(xs), max(xs), min(ys), max(ys))

    def render(self, code: int, palette: str = " .:-=+*#%@") -> List[str]:
        """Desenha o glifo como arte ASCII (util no terminal)."""
        glyph = self.glyph(code)
        rows = []
        for y in range(self.height):
            line = "".join(
                palette[min(glyph.pixel(x, y), len(palette) - 1)]
                for x in range(self.width)
            )
            rows.append(line)
        return rows

    def write_png(
        self,
        path: str,
        codes: Sequence[int],
        scale: int = 4,
        columns: int = 16,
    ) -> Path:
        """Salva uma folha de glifos em PNG para conferencia visual."""
        if scale < 1:
            raise NdsError("escala do PNG precisa ser >= 1")
        codes = list(codes)
        if not codes:
            raise NdsError("nenhum codigo para desenhar")
        columns = max(1, min(columns, len(codes)))
        rows = (len(codes) + columns - 1) // columns
        cell_w = self.width * scale + 2
        cell_h = self.height * scale + 2
        width = columns * cell_w
        height = rows * cell_h
        pixels = bytearray(width * height * 3)
        for index in range(width * height):
            pixels[index * 3:index * 3 + 3] = b"\x20\x20\x30"
        shades = (0x1A, 0x66, 0xC8, 0xFF)
        for position, code in enumerate(codes):
            glyph = self.glyph(code)
            base_x = (position % columns) * cell_w + 1
            base_y = (position // columns) * cell_h + 1
            for y in range(self.height):
                for x in range(self.width):
                    value = min(glyph.pixel(x, y), 3)
                    color = shades[value]
                    for dy in range(scale):
                        offset = (
                            (base_y + y * scale + dy) * width
                            + base_x + x * scale
                        ) * 3
                        for dx in range(scale):
                            pixels[offset + dx * 3:offset + dx * 3 + 3] = bytes(
                                (color, color, color)
                            )
        raw = bytearray()
        for y in range(height):
            raw.append(0)
            raw += pixels[y * width * 3:(y + 1) * width * 3]
        target = Path(path)
        target.write_bytes(
            _png_signature()
            + _png_chunk(
                b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
            )
            + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + _png_chunk(b"IEND", b"")
        )
        return target


def _png_chunk(kind: bytes, payload: bytes) -> bytes:
    body = kind + payload
    return (
        struct.pack(">I", len(payload))
        + body
        + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
    )


def _png_signature() -> bytes:
    return b"\x89PNG\r\n\x1a\n"


# ---------------------------------------------------------------------------
# Acentos PT-BR nos slots livres 0x13C..0x1DF
# ---------------------------------------------------------------------------

#: Desenhos de acento em 8 colunas e 2 linhas. Cada caractere e um pixel:
#: ``.`` vazio, ``1`` antialias, ``2`` traco cheio. A posicao horizontal e
#: recalculada para centralizar o acento sobre a tinta do glifo base.
_ACCENT_ROWS: Dict[str, Tuple[str, ...]] = {
    # diagonal subindo para a direita
    "acute": ("....12..", "..12...."),
    # diagonal subindo para a esquerda
    "grave": ("..12....", "....12.."),
    # chapéu
    "circumflex": ("...12...", "..2..2.."),
    # onda
    "tilde": ("..22.22.", ".22.22.."),
    # trema
    "diaeresis": (".2...2..", ".2...2.."),
    # cedilha (gravada abaixo da linha de base)
    "cedilla": ("...2....", "..2....."),
}

_ACCENT_ABOVE_UPPER = 1
_ACCENT_ABOVE_LOWER = 3
_ACCENT_BELOW = 13

#: (caractere, codigo base, acento, posicao). A ordem define o codigo final:
#: o primeiro item vira 0x13C, o segundo 0x13D e assim por diante.
ACCENTED_CHARS: Tuple[Tuple[str, int, str, str], ...] = (
    ("Á", 0x20, "acute", "upper"),
    ("À", 0x20, "grave", "upper"),
    ("Â", 0x20, "circumflex", "upper"),
    ("Ã", 0x20, "tilde", "upper"),
    ("É", 0x24, "acute", "upper"),
    ("Ê", 0x24, "circumflex", "upper"),
    ("Í", 0x28, "acute", "upper"),
    ("Ó", 0x2E, "acute", "upper"),
    ("Ô", 0x2E, "circumflex", "upper"),
    ("Õ", 0x2E, "tilde", "upper"),
    ("Ú", 0x34, "acute", "upper"),
    ("Ü", 0x34, "diaeresis", "upper"),
    ("Ç", 0x22, "cedilla", "upper"),
    ("á", 0x3A, "acute", "lower"),
    ("à", 0x3A, "grave", "lower"),
    ("â", 0x3A, "circumflex", "lower"),
    ("ã", 0x3A, "tilde", "lower"),
    ("é", 0x3E, "acute", "lower"),
    ("ê", 0x3E, "circumflex", "lower"),
    ("í", 0x42, "acute", "lower_i"),
    ("ó", 0x48, "acute", "lower"),
    ("ô", 0x48, "circumflex", "lower"),
    ("õ", 0x48, "tilde", "lower"),
    ("ú", 0x4E, "acute", "lower"),
    ("ü", 0x4E, "diaeresis", "lower"),
    ("ç", 0x3C, "cedilla", "lower"),
)

#: Avanco minimo para os acentos caberem sem encostar no glifo seguinte.
_MIN_ACCENT_ADVANCE = 5

#: Linhas do glifo ``i`` que formam o pingo e precisam sair antes do acento.
_I_DOT_ROWS = (4, 5)

#: Glifos que a fonte original nao tem e a traducao PT-BR precisa. Usam os
#: slots livres logo depois dos acentos (0x156 em diante). Cada item e
#: ``(caractere, avanco, 16 linhas de 8 colunas)``.
EXTRA_GLYPHS: Tuple[Tuple[str, int, Tuple[str, ...]], ...] = (
    (
        "!",
        5,
        (
            "........",
            "........",
            "........",
            "........",
            "..2.....",
            "..2.....",
            "..2.....",
            "..2.....",
            "..2.....",
            "..1.....",
            "........",
            "........",
            "..2.....",
            "..1.....",
            "........",
            "........",
        ),
    ),
)

#: Primeiro codigo livre depois dos 26 acentos (0x13C + 26).
EXTRA_BASE_CODE = ACCENT_BASE_CODE + len(ACCENTED_CHARS)


def _blank_bitmap() -> List[List[int]]:
    return [[0] * NTT_GLYPH_WIDTH for _ in range(NTT_GLYPH_HEIGHT)]


def _pattern_rows(pattern: Sequence[str]) -> List[List[int]]:
    """Converte um desenho em texto (``.1 2``) para a matriz 8x16."""
    if len(pattern) != NTT_GLYPH_HEIGHT:
        raise NdsError(
            "desenho de glifo com %d linhas (esperado %d)"
            % (len(pattern), NTT_GLYPH_HEIGHT)
        )
    rows: List[List[int]] = []
    for line in pattern:
        if len(line) != NTT_GLYPH_WIDTH:
            raise NdsError(
                "linha de glifo com %d colunas (esperado %d)"
                % (len(line), NTT_GLYPH_WIDTH)
            )
        rows.append([int(char) if char != "." else 0 for char in line])
    return rows



def _bitmap_rows(glyph: NttGlyph) -> List[List[int]]:
    return [
        [glyph.pixel(x, y) for x in range(NTT_GLYPH_WIDTH)]
        for y in range(NTT_GLYPH_HEIGHT)
    ]


def _rows_to_bitmap(rows: Sequence[Sequence[int]]) -> bytes:
    out = bytearray(NTT_BITMAP_SIZE)
    for y, row in enumerate(rows):
        for x, value in enumerate(row):
            value = max(0, min(3, value)) & 0x0F
            index = y * NTT_BYTES_PER_ROW + x // 2
            if x % 2 == 0:
                out[index] = (out[index] & 0xF0) | value
            else:
                out[index] = (out[index] & 0x0F) | (value << 4)
    return bytes(out)


def _accent_ink(pattern: Sequence[str]) -> Tuple[int, int]:
    columns = [
        x
        for row in pattern
        for x, char in enumerate(row)
        if char in "12"
    ]
    if not columns:
        raise NdsError("acento sem pixels")
    return min(columns), max(columns)


def _place_accent(
    rows: List[List[int]],
    pattern: Sequence[str],
    top: int,
    center: int,
) -> None:
    left, right = _accent_ink(pattern)
    width = right - left + 1
    shift = int(round(center - (left + right) / 2.0))
    shift = max(-left, min(NTT_GLYPH_WIDTH - 1 - right, shift))
    for dy, line in enumerate(pattern):
        y = top + dy
        if not 0 <= y < NTT_GLYPH_HEIGHT:
            raise NdsError("acento fora da celula do glifo")
        for x, char in enumerate(line):
            if char not in "12":
                continue
            target = x + shift
            if 0 <= target < NTT_GLYPH_WIDTH:
                rows[y][target] = max(rows[y][target], int(char))


def accent_glyphs(font: NttFont) -> Dict[int, str]:
    """Grava os glifos acentuados na fonte e devolve ``codigo -> caractere``.

    Os codigos comecam em ``ACCENT_BASE_CODE`` (0x13C) e substituem os
    glifos de preenchimento que a ROM original guarda nessa faixa.

    Returns:
        dict com o codigo de cada caractere acentuado novo.
    """
    mapping: Dict[int, str] = {}
    for position, (char, base_code, accent, region) in enumerate(
        ACCENTED_CHARS
    ):
        code = ACCENT_BASE_CODE + position
        if code >= len(font.glyphs):
            raise NdsError("fonte sem slots livres para acentos")
        base = font.glyph(base_code)
        rows = _bitmap_rows(base)
        if region == "lower_i":
            for y in _I_DOT_ROWS:
                rows[y] = [0] * NTT_GLYPH_WIDTH
        x0, x1, _y0, _y1 = font.ink_bounds(base_code)
        center = (x0 + x1) / 2.0
        pattern = _ACCENT_ROWS[accent]
        if accent == "cedilla":
            top = _ACCENT_BELOW
        elif region == "upper":
            top = _ACCENT_ABOVE_UPPER
        elif region == "lower":
            top = _ACCENT_ABOVE_LOWER
        else:
            top = _ACCENT_ABOVE_LOWER
        _place_accent(rows, pattern, top, center)
        advance = max(base.advance, _MIN_ACCENT_ADVANCE)
        font.set_glyph(code, advance, _rows_to_bitmap(rows))
        mapping[code] = char
    return mapping


def extra_glyphs(font: NttFont) -> Dict[int, str]:
    """Grava em ``font`` os glifos que a fonte original nao tem (``!``).

    Usa os slots livres depois dos acentos, a partir de ``EXTRA_BASE_CODE``
    (0x156). Nao mexe nos 0x13C..0x155 reservados pelos acentos.
    """
    mapping: Dict[int, str] = {}
    for offset, (char, advance, pattern) in enumerate(EXTRA_GLYPHS):
        code = EXTRA_BASE_CODE + offset
        if code >= len(font.glyphs):
            raise NdsError("fonte sem slots livres para glifos extras")
        font.set_glyph(code, advance, _rows_to_bitmap(_pattern_rows(pattern)))
        mapping[code] = char
    return mapping


def build_glyphs(font: NttFont) -> Dict[int, str]:
    """Mapa completo da fonte estendida: acentos PT-BR + glifos extras."""
    mapping = accent_glyphs(font)
    mapping.update(extra_glyphs(font))
    return mapping


#: Numero de codigos que a fonte precisa ter para receber todos os acentos e
#: glifos extras (0x157 = 343 codigos).
EXTENDED_GLYPH_COUNT = EXTRA_BASE_CODE + len(EXTRA_GLYPHS)


def _require_accent_bases(font: NttFont) -> None:
    """Falha se a fonte nao tem a letra base de algum acento.

    ``accent_glyphs`` copia o bitmap da base; base vazia (fonte de menu sem
    ASCII) produziria acento sobre celula em branco, invisivel no jogo.
    """
    for char, base_code, _accent, _region in ACCENTED_CHARS:
        x0, x1, _y0, _y1 = font.ink_bounds(base_code)
        if x1 < x0:
            raise NdsError(
                "fonte sem o glifo base 0x%04X para o acento '%s'"
                % (base_code, char)
            )


def _check_accent_slots(font: NttFont) -> None:
    """Recusa sobrescrever glifo real nos codigos que os acentos ocupam.

    A fonte do menu tem 320 codigos, entao 0x13C..0x13F caem dentro da faixa
    dos acentos. Nessa fonte o fim e preenchido com o MESMO glifo repetido
    (marcador de "sem glifo"): sobrescrever isso e seguro. Um slot com
    desenho diferente seria texto real do menu perdido em silencio, entao o
    build para com o codigo na mensagem em vez de apagar o glifo.

    Fontes com ``EXTENDED_GLYPH_COUNT`` codigos ou mais ja cobrem a faixa
    inteira e nao precisam de preenchimento (nada e adicionado no fim).
    """
    if len(font.glyphs) >= EXTENDED_GLYPH_COUNT:
        return
    if not font.glyphs:
        return
    filler = font.glyphs[-1]
    filler_key = (filler.advance, bytes(filler.bitmap))
    for code in range(ACCENT_BASE_CODE, len(font.glyphs)):
        glyph = font.glyphs[code]
        if (glyph.advance, bytes(glyph.bitmap)) == filler_key:
            continue
        x0, x1, _y0, _y1 = font.ink_bounds(code)
        if x1 >= x0:
            raise NdsError(
                "slot 0x%04X da fonte do menu tem glifo real (avanco %d); os "
                "acentos PT-BR ocupariam esse codigo e apagariam o glifo"
                % (code, glyph.advance)
            )


def extend_font(
    font: NttFont,
    minimum_glyphs: Optional[int] = None,
    require_base: bool = False,
) -> Dict[int, str]:
    """Completa a fonte e grava acentos PT-BR + glifos extras nela.

    Fontes com menos codigos que o necessario (a ``font_dg`` do menu tem 320)
    ganham glifos vazios no fim: os acentos e o ``!`` ocupam
    ``0x13C``..``0x156``, que nao sao os ultimos codigos da fonte. ``require_base=True`` exige a letra base de
    cada acento na fonte (ver ``_require_accent_bases``) e os slots que serao
    sobrescritos precisam ser preenchimento, nunca glifo real (ver
    ``_check_accent_slots``).

    Returns:
        dict ``codigo -> caractere`` dos glifos gravados.
    """
    target = EXTENDED_GLYPH_COUNT
    if minimum_glyphs is not None:
        target = max(target, int(minimum_glyphs))
    _check_accent_slots(font)
    while len(font.glyphs) < target:
        font.glyphs.append(
            NttGlyph(advance=0, reserved=0, bitmap=bytes(NTT_BITMAP_SIZE))
        )
    if require_base:
        _require_accent_bases(font)
    return build_glyphs(font)


def encode_text(text: str, glyphs: Optional[Dict[int, str]] = None,
                accents: bool = True) -> List[int]:
    """Converte texto em codigos u16 de glifo.

    Aceita os tokens ``{BR}``, ``{END}``, ``{TERM}`` e ``{0xXXXX}`` gerados
    por ``nds.decode_codes``, e os caracteres acentuados adicionados pela
    fonte estendida.
    """
    table: Dict[str, int] = {}
    for code, char in GLYPHS.items():
        table.setdefault(char, code)
    if glyphs:
        for code, char in glyphs.items():
            table[char] = code
    elif accents:
        for position, (char, _base, _accent, _region) in enumerate(
            ACCENTED_CHARS
        ):
            table[char] = ACCENT_BASE_CODE + position
    tokens = {
        "{BR}": 0xFFFD,
        "{END}": 0xFFFE,
        "{TERM}": 0xFFFF,
    }
    codes: List[int] = []
    index = 0
    while index < len(text):
        for token, value in tokens.items():
            if text.startswith(token, index):
                codes.append(value)
                index += len(token)
                break
        else:
            if text.startswith("{0x", index):
                end = text.find("}", index)
                if end > 0:
                    raw = text[index + 3:end]
                    try:
                        codes.append(int(raw, 16))
                    except ValueError as exc:
                        raise NdsError(
                            "codigo hexadecimal invalido: %r" % raw
                        ) from exc
                    index = end + 1
                    continue
            char = text[index]
            if char not in table:
                raise NdsError("caractere sem glifo na fonte: %r" % char)
            codes.append(table[char])
            index += 1
    return codes


# ---------------------------------------------------------------------------
# MSG.PAK
# ---------------------------------------------------------------------------


@dataclass
class MsgEntry:
    """String do MSG.PAK com o trecho cru original preservado."""

    group: int
    index: int
    pak_offset: int
    raw: bytes
    codes: Tuple[int, ...]
    terminator: Optional[int]

    @property
    def text(self) -> str:
        return decode_codes(self.codes)


@dataclass
class MsgDocument:
    """MSG.PAK editavel com round-trip byte-exato."""

    data: bytes
    groups: List[List[MsgEntry]] = field(default_factory=list)
    group_offsets: List[int] = field(default_factory=list)
    group_sizes: List[int] = field(default_factory=list)
    group_flags: List[int] = field(default_factory=list)
    _edits: Dict[Tuple[int, int], bytes] = field(default_factory=dict)

    @classmethod
    def parse(cls, data: bytes, base_offset: int = 0) -> "MsgDocument":
        parsed: List[List[MsgString]] = parse_msg_pak(data, base_offset)
        count = len(parsed)
        document = cls(data=data)
        for group in range(count):
            rel_offset, raw_size = struct.unpack_from("<II", data, 4 + group * 8)
            size = raw_size & 0x7FFFFFFF
            document.group_offsets.append(rel_offset)
            document.group_sizes.append(size)
            document.group_flags.append(raw_size & 0x80000000)
            items: List[MsgEntry] = []
            strings = parsed[group]
            for index, item in enumerate(strings):
                start = item.pak_offset
                if index + 1 < len(strings):
                    end = strings[index + 1].pak_offset
                else:
                    end = rel_offset + size
                if end < start or end > len(data):
                    raise NdsError(
                        "intervalo de string inconsistente no grupo %d" % group
                    )
                items.append(
                    MsgEntry(
                        group=group,
                        index=index,
                        pak_offset=start,
                        raw=data[start:end],
                        codes=item.codes,
                        terminator=item.terminator,
                    )
                )
            document.groups.append(items)
        return document

    # -- leitura ---------------------------------------------------------

    def __len__(self) -> int:
        return sum(len(group) for group in self.groups)

    def entry(self, group: int, index: int) -> MsgEntry:
        try:
            return self.groups[group][index]
        except IndexError as exc:
            raise NdsError(
                "string inexistente: grupo %d indice %d" % (group, index)
            ) from exc

    def text(
        self,
        group: int,
        index: int,
        glyphs: Optional[Dict[int, str]] = None,
    ) -> str:
        return decode_codes(self.entry(group, index).codes, glyphs)

    def texts(self, glyphs: Optional[Dict[int, str]] = None) -> List[str]:
        return [
            decode_codes(entry.codes, glyphs)
            for group in self.groups
            for entry in group
            if entry.codes
        ]

    # -- escrita ---------------------------------------------------------

    def _span(self, group: int, index: int) -> bytes:
        edit = self._edits.get((group, index))
        if edit is not None:
            return edit
        return self.groups[group][index].raw

    def set_codes(
        self,
        group: int,
        index: int,
        codes: Sequence[int],
        terminator: Optional[int] = -1,
    ) -> None:
        """Substitui os codigos de uma string.

        ``terminator=-1`` mantem o terminador original; ``None`` remove.
        """
        entry = self.entry(group, index)
        if terminator == -1:
            terminator = entry.terminator
        payload = bytearray()
        for code in codes:
            if not 0 <= code <= 0xFFFF:
                raise NdsError("codigo fora da faixa u16: %r" % (code,))
            payload += struct.pack("<H", code)
        if terminator is not None:
            payload += struct.pack("<H", terminator)
        if len(payload) % 2:
            raise NdsError("string com tamanho impar")
        self._edits[(group, index)] = bytes(payload)

    def set_text(
        self,
        group: int,
        index: int,
        text: str,
        glyphs: Optional[Dict[int, str]] = None,
    ) -> None:
        self.set_codes(group, index, encode_text(text, glyphs))

    def revert(self, group: int, index: int) -> None:
        self._edits.pop((group, index), None)

    def build(self) -> bytes:
        """Serializa o documento inteiro.

        Strings nao editadas reaproveitam os bytes originais, inclusive
        terminadores e folga interna, o que garante round-trip byte-exato.
        """
        count = len(self.groups)
        out = bytearray(4 + 8 * count)
        struct.pack_into("<I", out, 0, count)
        for group in range(count):
            entries = self.groups[group]
            if not entries:
                struct.pack_into(
                    "<II", out, 4 + 8 * group, len(out), self.group_flags[group]
                )
                continue
            if len(out) % 4:
                out += b"\x00" * (4 - len(out) % 4)
            start = len(out)
            table_size = 4 * len(entries)
            offsets: List[int] = []
            body = bytearray()
            position = table_size
            for index in range(len(entries)):
                span = self._span(group, index)
                offsets.append(position)
                body += span
                position += len(span)
            blob = struct.pack("<%dI" % len(offsets), *offsets) + bytes(body)
            out += blob
            struct.pack_into(
                "<II", out, 4 + 8 * group, start, len(blob) | self.group_flags[group]
            )
        return bytes(out)

    def changed(self) -> bool:
        return bool(self._edits)


# ---------------------------------------------------------------------------
# Repack do Nitro FS
# ---------------------------------------------------------------------------


@dataclass
class RomRepack:
    """Resultado do repack."""

    path: Path
    size: int
    replaced: List[str] = field(default_factory=list)
    free_start: int = 0
    checksum_updated: bool = False
    in_place: List[str] = field(default_factory=list)
    relocated: List[str] = field(default_factory=list)


def _align(value: int, alignment: int) -> int:
    if alignment <= 1:
        return value
    rest = value % alignment
    return value if rest == 0 else value + alignment - rest


def nitro_crc16(header: bytes) -> int:
    """CRC16 (poly 0xA001 refletido, init 0xFFFF) do cabecalho da ROM.

    E o ``GetCRC16`` do GBATEK: deslocamento a direita com polinomio 0xA001,
    e nao o 0x1021 (MSB-first) usado antes.
    """
    crc = 0xFFFF
    for byte in header:
        crc ^= byte
        for _ in range(8):
            if crc & 1:
                crc = ((crc >> 1) ^ 0xA001) & 0xFFFF
            else:
                crc = crc >> 1
    return crc


def _padding_ok(data: bytes) -> bool:
    """True quando o trecho e padding uniforme (0x00 ou 0xFF)."""
    return not data or len(set(data)) == 1


def repack_rom(
    rom_path: str,
    output_path: str,
    replacements: Optional[Dict[str, bytes]] = None,
    alignment: int = 0x200,
) -> RomRepack:
    """Grava uma copia da ROM com arquivos do Nitro FS substituidos.

    Estrategia conservadora:

    1. se o arquivo novo cabe no espaco do arquivo original (tamanho atual
       mais a folga ate o proximo arquivo), ele e regravado no mesmo
       offset, e nenhum ponteiro do jogo muda;
    2. caso contrario o arquivo vai para a area livre depois do ultimo
       arquivo, e a entrada da FAT passa a apontar para o novo offset.

    A ROM de origem nunca e aberta para escrita.
    """
    replacements = dict(replacements or {})
    rom = NdsRom.load(rom_path)
    source = Path(rom_path)
    target = Path(output_path)
    if source.resolve() == target.resolve():
        raise NdsError("o destino do repack nao pode ser a ROM original")
    if rom.size < 0x200:
        raise NdsError("ROM pequena demais")

    ends = []
    for offset, raw in rom.fat_entries:
        value = raw & 0x7FFFFFFF
        ends.append(value if rom.fat_end_offsets else offset + value)
    free_start = _align(max(ends) if ends else 0, alignment)

    # Limite de cada arquivo: offset do proximo arquivo (ou area livre).
    ordered = sorted(
        (record.offset, record.offset + record.size)
        for record in rom.files.values()
    )
    starts = [start for start, _end in ordered]
    next_start: Dict[int, int] = {}
    for index, (start, end) in enumerate(ordered):
        following = bisect.bisect_left(starts, end, index + 1)
        next_start[start] = (
            starts[following] if following < len(starts) else free_start
        )

    placements: List[Tuple[NitroFile, int, bytes, bool]] = []
    cursor = free_start
    for name, data in replacements.items():
        record = rom.find_file(name)
        if record is None:
            raise NdsError("arquivo ausente no Nitro FS: %s" % name)
        original = rom.read(record.offset, record.size)
        if original == data:
            continue
        if len(data) > 0x7FFFFFFF:
            raise NdsError("arquivo grande demais para a FAT")
        limit = next_start.get(record.offset, free_start)
        room = limit - record.offset
        if len(data) <= room:
            extra = len(data) - len(original)
            if extra > 0:
                region = rom.read(record.offset + len(original), extra)
                if not _padding_ok(region):
                    raise NdsError(
                        "crescimento de %s invade dados do proximo arquivo"
                        % name
                    )
            placements.append((record, record.offset, data, True))
        else:
            placements.append((record, cursor, data, False))
            cursor = _align(cursor + len(data), alignment)

    result = RomRepack(path=target, size=rom.size, free_start=free_start)
    target.parent.mkdir(parents=True, exist_ok=True)
    chunk = 1 << 20
    # Copia a ROM inteira primeiro e fecha o arquivo; a escrita seguinte
    # abre um segundo handle e nao pode competir com o buffer da copia.
    with open(source, "rb") as reader, open(target, "wb") as writer:
        while True:
            block = reader.read(chunk)
            if not block:
                break
            writer.write(block)

    if not placements:
        return result

    moved = [item for item in placements if not item[3]]
    if moved:
        end = max(offset + len(data) for _r, offset, data, _p in moved)
        if end > rom.size:
            raise NdsError(
                "sem espaco livre na ROM para o repack (precisa de %d"
                " bytes, disponivel %d)" % (end, rom.size)
            )
        # A cauda da ROM alvo vem preenchida com 0xFF (padding de dump)
        # ou com 0x00; outro conteudo indica area em uso.
        if not _padding_ok(rom.read(free_start, end - free_start)):
            raise NdsError(
                "area livre 0x%08X..0x%08X nao e padding uniforme"
                % (free_start, end)
            )

    header = bytearray(rom.header)
    total_used = struct.unpack_from("<I", header, 0x80)[0]
    highest = total_used
    fat_patches: Dict[int, Tuple[int, int]] = {}
    with open(target, "r+b") as handle:
        for record, offset, data, in_place in placements:
            handle.seek(offset)
            handle.write(data)
            fat_patches[record.file_id] = (offset, len(data))
            highest = max(highest, offset + len(data))
            result.replaced.append(record.path)
            (result.in_place if in_place else result.relocated).append(
                record.path
            )
        for file_id, (offset, size) in fat_patches.items():
            entry_offset = rom.fat_offset + file_id * 8
            _original_offset, original_raw = rom.fat_entries[file_id]
            flag = original_raw & 0x80000000
            value = offset + size if rom.fat_end_offsets else size
            handle.seek(entry_offset)
            handle.write(struct.pack("<II", offset, value | flag))
        if highest > total_used:
            struct.pack_into("<I", header, 0x80, highest)
        checksum = nitro_crc16(bytes(header[:0x15E]))
        if bytes(header[0x15E:0x160]) != struct.pack("<H", checksum):
            struct.pack_into("<H", header, 0x15E, checksum)
            result.checksum_updated = True
        if bytes(header) != rom.header:
            handle.seek(0)
            handle.write(bytes(header))
    return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _parse_args(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="nds_write",
        description=(
            "Repack de ROM NDS: fonte com acentos PT-BR e MSG.PAK editado. "
            "Nunca escreve na ROM de origem."
        ),
    )
    parser.add_argument("--rom", required=True, help="ROM .nds de origem")
    parser.add_argument("--out", required=True, help="caminho da ROM nova")
    parser.add_argument(
        "--font",
        default="dat/font/font00.ntt",
        help="caminho da fonte dentro do Nitro FS",
    )
    parser.add_argument(
        "--accents",
        action="store_true",
        help="grava os glifos acentuados PT-BR e o MSG.PAK correspondente",
    )
    parser.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="GRUPO:INDICE=TEXTO",
        help="substitui a string (pode repetir)",
    )
    parser.add_argument(
        "--png",
        help="salva folha de conferencia dos glifos acentuados",
    )
    parser.add_argument(
        "--show",
        action="store_true",
        help="imprime os glifos alterados como arte ASCII",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    rom = NdsRom.load(args.rom)
    font_record = rom.find_file(args.font)
    if font_record is None:
        print("fonte nao encontrada: %s" % args.font, file=sys.stderr)
        return 2
    font = NttFont.parse(rom.read(font_record.offset, font_record.size))
    if font.build() != rom.read(font_record.offset, font_record.size):
        print("round-trip da fonte falhou", file=sys.stderr)
        return 3

    replacements: Dict[str, bytes] = {}
    accent_map: Dict[int, str] = {}
    if args.accents:
        accent_map = accent_glyphs(font)
        replacements[font_record.path] = font.build()

    msg_record = rom.find_file(MSG_PAK_NAME)
    document: Optional[MsgDocument] = None
    if msg_record is not None:
        document = MsgDocument.parse(
            rom.read(msg_record.offset, msg_record.size), msg_record.offset
        )
        if document.build() != rom.read(msg_record.offset, msg_record.size):
            print("round-trip do MSG.PAK falhou", file=sys.stderr)
            return 3
        for spec in args.set:
            try:
                where, text = spec.split("=", 1)
                group, index = where.split(":", 1)
                document.set_text(int(group), int(index), text, accent_map)
            except ValueError:
                print("--set invalido: %r" % spec, file=sys.stderr)
                return 2
        if document.changed() or args.accents:
            replacements[msg_record.path] = document.build()

    result = repack_rom(args.rom, args.out, replacements)
    print("ROM gravada em %s (%d bytes)" % (result.path, result.size))
    if result.in_place:
        print("gravados no mesmo offset:")
        for name in result.in_place:
            print("  %s" % name)
    if result.relocated:
        print("realocados para a area livre a partir de 0x%08X:"
              % result.free_start)
        for name in result.relocated:
            print("  %s" % name)
    if not result.replaced:
        print("nenhum arquivo alterado (copia identica)")
    if result.checksum_updated:
        print("checksum do cabecalho recalculado")

    if args.png:
        codes = sorted(accent_map) or list(range(0x20, 0x40))
        font.write_png(args.png, codes)
        print("PNG de conferencia: %s" % args.png)
    if args.show:
        for code in sorted(accent_map) or list(range(0x20, 0x40)):
            print("=== 0x%03X %s (avanco %d)" % (
                code, accent_map.get(code, ""), font.glyph(code).advance
            ))
            for line in font.render(code):
                print("   " + line)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
