# -*- coding: utf-8 -*-
"""Testes da escrita NDS: fonte .ntt, MSG.PAK e repack do Nitro FS.

Cobertura:
- formato da fonte .ntt (cabecalho de 8 bytes, glifos de 66 bytes);
- round-trip byte-exato da fonte e do MSG.PAK;
- geracao dos glifos acentuados PT-BR nos slots 0x13C..0x1DF;
- encode_text (tokens, acentos, caractere desconhecido);
- edicao de string com recomputo de offsets do grupo;
- CRC16 do cabecalho (poly 0xA001 refletido) contra valor de referencia;
- repack: copia identica sem mudancas, patch no mesmo offset,
  realocacao para a area livre, recusa de destino invalido e checksum.

Somente biblioteca padrao. Mensagens em pt-BR sem acento.
"""
import hashlib
import os
import struct
import tempfile
import unittest
from pathlib import Path

from tradutordgames.adapters import nds, nds_write

REAL_ROM = os.environ.get("TRADUTORDGAMES_NDS_ROM")

FONT_PATH = "dat/font/font00.ntt"
SYNTH_FONT = "FONT.NTT"


def _font(glyphs):
    """Monta uma fonte .ntt com os glifos ``(avanco, bitmap)`` dados."""
    total = nds_write.NTT_HEADER_SIZE + len(glyphs) * nds_write.NTT_GLYPH_SIZE
    out = bytearray(struct.pack("<IHH", total - 4, 8, 16))
    for advance, bitmap in glyphs:
        out.append(advance)
        out.append(0)
        out += bitmap
    return bytes(out)


def _blank_bitmap():
    return b"\x00" * nds_write.NTT_BITMAP_SIZE


def _solid_bitmap(value=2):
    return bytes([(value << 4) | value] * nds_write.NTT_BITMAP_SIZE)


def _pak(groups):
    """Monta um MSG.PAK a partir de uma lista de listas de codigos."""
    count = len(groups)
    header = bytearray(4 + 8 * count)
    struct.pack_into("<I", header, 0, count)
    out = bytearray(header)
    for index, strings in enumerate(groups):
        if not strings:
            struct.pack_into("<II", out, 4 + 8 * index, len(out), 0x80000000)
            continue
        if len(out) % 4:
            out += b"\x00" * (4 - len(out) % 4)
        start = len(out)
        table_size = 4 * len(strings)
        body = bytearray()
        offsets = []
        for codes in strings:
            offsets.append(table_size + len(body))
            body += struct.pack("<%dH" % len(codes), *codes)
        blob = struct.pack("<%dI" % len(offsets), *offsets) + bytes(body)
        out += blob
        struct.pack_into("<II", out, 4 + 8 * index, start, len(blob) | 0x80000000)
    return bytes(out)


def _rom(path, files, end_offsets=True, tail_size=0x2000, tail_byte=0xFF):
    """Cria uma ROM NDS sintetica com os arquivos nomeados dados."""
    names = list(files)
    fnt_offset = 0x300
    fat_offset = 0x500
    base = 0x800
    offsets = {}
    cursor = base
    for name in names:
        offsets[name] = cursor
        cursor += len(files[name]) + 0x40

    header = bytearray(0x200)
    header[0:12] = b"TESTNDS".ljust(12, b"\x00")
    header[0x0C:0x10] = b"TSTJ"
    fnt = b"\x00" * 4 + struct.pack("<HH", 0, 1)
    for name in names:
        fnt += bytes([len(name)]) + name.encode("ascii")
    fnt += b"\x00"
    fat = bytearray()
    for name in names:
        value = offsets[name] + len(files[name]) if end_offsets else len(
            files[name]
        )
        fat += struct.pack("<II", offsets[name], value)
    struct.pack_into(
        "<8I", header, 0x20, 0x200, 0x200, 0x02000000, 4, 0, 0, 0, 0
    )
    struct.pack_into("<4I", header, 0x40, fnt_offset, len(fnt), fat_offset, len(fat))

    total = cursor + tail_size
    struct.pack_into("<I", header, 0x80, cursor)
    struct.pack_into("<H", header, 0x15E, nds_write.nitro_crc16(bytes(header[:0x15E])))
    data = bytearray(b"\x00" * total)
    data[0:0x200] = header
    data[fnt_offset:fnt_offset + len(fnt)] = fnt
    data[fat_offset:fat_offset + len(fat)] = fat
    for name in names:
        start = offsets[name]
        data[start:start + len(files[name])] = files[name]
    data[cursor:total] = bytes([tail_byte]) * tail_size
    path.write_bytes(bytes(data))
    return path


def _hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class HeaderChecksumTests(unittest.TestCase):
    """CRC16 do cabecalho da ROM (poly 0xA001 refletido, init 0xFFFF)."""

    def test_known_check_value(self):
        # valor publicado do CRC-16/MODBUS, que usa o mesmo polinomio e init
        self.assertEqual(nds_write.nitro_crc16(b"123456789"), 0x4B37)

    def test_empty_is_init(self):
        self.assertEqual(nds_write.nitro_crc16(b""), 0xFFFF)


class NttFontTests(unittest.TestCase):
    def setUp(self):
        self.data = _font(
            [(4, _blank_bitmap()), (6, _solid_bitmap()), (8, _solid_bitmap(1))]
        )

    def test_parse_header(self):
        font = nds_write.NttFont.parse(self.data)
        self.assertEqual(font.width, 8)
        self.assertEqual(font.height, 16)
        self.assertEqual(len(font), 3)
        self.assertEqual(font.glyph(0).advance, 4)
        self.assertEqual(font.glyph(0).bitmap, _blank_bitmap())
        self.assertEqual(font.glyph(1).bitmap, _solid_bitmap())

    def test_round_trip_is_byte_exact(self):
        font = nds_write.NttFont.parse(self.data)
        self.assertEqual(font.build(), self.data)

    def test_rejects_truncated(self):
        with self.assertRaises(nds.NdsError):
            nds_write.NttFont.parse(b"\x00" * 8 + b"\x00" * 10)

    def test_rejects_wrong_dimensions(self):
        bad = struct.pack("<IHH", 0x42, 16, 16) + b"\x00" * 0x42
        with self.assertRaises(nds.NdsError):
            nds_write.NttFont.parse(bad)

    def test_pixel_reads_low_nibble_first(self):
        font = nds_write.NttFont.parse(self.data)
        glyph = font.glyph(1)
        self.assertEqual(glyph.pixel(0, 0), 2)
        self.assertEqual(glyph.pixel(1, 0), 2)
        self.assertEqual(font.glyph(0).pixel(0, 0), 0)

    def test_ink_bounds(self):
        font = nds_write.NttFont.parse(self.data)
        self.assertEqual(font.ink_bounds(0), (0, -1, 0, -1))
        self.assertEqual(font.ink_bounds(1), (0, 7, 0, 15))

    def test_set_glyph_round_trip(self):
        font = nds_write.NttFont.parse(self.data)
        font.set_glyph(1, 5, _blank_bitmap())
        rebuilt = nds_write.NttFont.parse(font.build())
        self.assertEqual(rebuilt.glyph(1).advance, 5)
        self.assertEqual(rebuilt.glyph(1).bitmap, _blank_bitmap())

    def test_set_glyph_rejects_bad_bitmap(self):
        font = nds_write.NttFont.parse(self.data)
        with self.assertRaises(nds.NdsError):
            font.set_glyph(1, 5, b"\x00")

    def test_render_is_ascii(self):
        font = nds_write.NttFont.parse(self.data)
        rows = font.render(1)
        self.assertEqual(len(rows), 16)
        self.assertTrue(all(len(row) == 8 for row in rows))
        self.assertEqual(rows[0], "::" * 4)
        self.assertEqual(font.render(0)[0], " " * 8)


class AccentTests(unittest.TestCase):
    def setUp(self):
        # fonte de 0x13C + 26 glifos: espaco, laterais e slots livres
        glyphs = [(4, _blank_bitmap())]
        base = {
            0x20: chr(0x41),  # A
            0x22: chr(0x43),  # C
            0x24: chr(0x45),  # E
            0x28: chr(0x49),  # I
            0x2E: chr(0x4F),  # O
            0x34: chr(0x55),  # U
            0x3A: chr(0x61),  # a
            0x3C: chr(0x63),  # c
            0x3E: chr(0x65),  # e
            0x42: chr(0x69),  # i
            0x48: chr(0x6F),  # o
            0x4E: chr(0x75),  # u
        }
        while len(glyphs) < nds_write.ACCENT_BASE_CODE:
            index = len(glyphs)
            if index in base:
                glyphs.append((7, _solid_bitmap(2)))
            else:
                glyphs.append((6, _blank_bitmap()))
        while len(glyphs) < nds_write.ACCENT_BASE_CODE + 40:
            glyphs.append((8, _solid_bitmap(1)))
        self.data = _font(glyphs)
        self.font = nds_write.NttFont.parse(self.data)
        self.base_before = [
            g.bitmap for g in self.font.glyphs[: nds_write.ACCENT_BASE_CODE]
        ]

    def test_creates_one_glyph_per_accented_char(self):
        mapping = nds_write.accent_glyphs(self.font)
        self.assertEqual(len(mapping), len(nds_write.ACCENTED_CHARS))
        self.assertEqual(sorted(mapping), list(range(
            nds_write.ACCENT_BASE_CODE,
            nds_write.ACCENT_BASE_CODE + len(nds_write.ACCENTED_CHARS),
        )))
        self.assertEqual(mapping[nds_write.ACCENT_BASE_CODE], "Á")
        self.assertEqual(mapping[nds_write.ACCENT_BASE_CODE + 13], "á")

    def test_base_glyphs_untouched(self):
        nds_write.accent_glyphs(self.font)
        after = [g.bitmap for g in self.font.glyphs[: nds_write.ACCENT_BASE_CODE]]
        self.assertEqual(after, self.base_before)

    def test_accented_glyphs_differ_from_placeholder(self):
        mapping = nds_write.accent_glyphs(self.font)
        code = min(mapping)
        self.assertNotEqual(
            self.font.glyph(code).bitmap, _solid_bitmap(1)
        )
        self.assertTrue(any(
            self.font.glyph(code).pixel(x, y)
            for y in range(3)
            for x in range(8)
        ))

    def test_accented_font_round_trip(self):
        nds_write.accent_glyphs(self.font)
        rebuilt = self.font.build()
        self.assertEqual(nds_write.NttFont.parse(rebuilt).build(), rebuilt)

    def test_cedilla_goes_below_baseline(self):
        mapping = nds_write.accent_glyphs(self.font)
        code = max(mapping)  # "ç"
        self.assertEqual(mapping[code], "ç")
        glyph = self.font.glyph(code)
        self.assertTrue(
            any(glyph.pixel(x, y) for y in (13, 14) for x in range(8))
        )

    def test_encode_and_decode_round_trip(self):
        mapping = nds_write.accent_glyphs(self.font)
        text = "AÇÃO pão você irmã avô índio"
        codes = nds_write.encode_text(text, mapping)
        table = dict(nds.GLYPHS)
        table.update(mapping)
        self.assertEqual(nds.decode_codes(codes, table), text)

    def test_encode_text_keeps_tokens(self):
        codes = nds_write.encode_text("{BR}AB{0x1234}{TERM}")
        self.assertEqual(codes[0], 0xFFFD)
        self.assertEqual(codes[-1], 0xFFFF)
        self.assertIn(0x1234, codes)

    def test_encode_text_rejects_unknown_char(self):
        with self.assertRaises(nds.NdsError):
            nds_write.encode_text("漢")


class MsgDocumentTests(unittest.TestCase):
    def setUp(self):
        self.pak = _pak([
            [[0x20, 0x21, 0xFFFF], [0x22, 0xFFFF]],
            [],
            [[0x23, 0x24, 0xFFFF]],
        ])
        self.doc = nds_write.MsgDocument.parse(self.pak)

    def test_round_trip_is_byte_exact(self):
        self.assertEqual(self.doc.build(), self.pak)

    def test_counts(self):
        self.assertEqual(len(self.doc), 3)
        self.assertEqual(len(self.doc.groups), 3)
        self.assertEqual(self.doc.groups[1], [])

    def test_texts(self):
        self.assertEqual(self.doc.text(0, 0), "AB")
        self.assertEqual(self.doc.text(0, 1), "C")
        self.assertEqual(self.doc.text(2, 0), "DE")

    def test_edit_only_changes_target_string(self):
        self.doc.set_text(0, 1, "XYZ")
        rebuilt = nds_write.MsgDocument.parse(self.doc.build())
        self.assertEqual(rebuilt.text(0, 0), "AB")
        self.assertEqual(rebuilt.text(0, 1), "XYZ")
        self.assertEqual(rebuilt.text(2, 0), "DE")
        self.assertEqual(len(rebuilt), len(self.doc))

    def test_edit_keeps_terminator(self):
        self.doc.set_codes(0, 1, [0x20], terminator=0xFFFE)
        entry = nds_write.MsgDocument.parse(self.doc.build()).entry(0, 1)
        self.assertEqual(entry.terminator, 0xFFFE)
        self.assertEqual(entry.codes, (0x20,))

    def test_edit_can_shrink_and_grow(self):
        self.doc.set_text(0, 0, "A")
        shrunk = nds_write.MsgDocument.parse(self.doc.build())
        self.assertEqual(shrunk.text(0, 0), "A")
        self.assertEqual(shrunk.text(0, 1), "C")
        self.doc.set_text(0, 0, "ABCDEFGH")
        grown = nds_write.MsgDocument.parse(self.doc.build())
        self.assertEqual(grown.text(0, 0), "ABCDEFGH")
        self.assertEqual(grown.text(0, 1), "C")

    def test_groups_stay_aligned(self):
        self.doc.set_text(0, 0, "ABCDE")
        data = self.doc.build()
        count = struct.unpack_from("<I", data, 0)[0]
        for index in range(count):
            offset = struct.unpack_from("<I", data, 4 + 8 * index)[0]
            self.assertEqual(offset % 4, 0)

    def test_revert(self):
        self.doc.set_text(0, 0, "Z")
        self.assertTrue(self.doc.changed())
        self.doc.revert(0, 0)
        self.assertFalse(self.doc.changed())
        self.assertEqual(self.doc.build(), self.pak)

    def test_rejects_unknown_string(self):
        with self.assertRaises(nds.NdsError):
            self.doc.set_text(0, 9, "A")


class RepackTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.font = _font([(4, _blank_bitmap())] * 40)
        self.pak = _pak([[[0x20, 0xFFFF]]])
        self.rom = _rom(
            self.root / "game.nds",
            {SYNTH_FONT: self.font, "MSG.PAK": self.pak},
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_copy_without_changes_is_identical(self):
        out = self.root / "out.nds"
        result = nds_write.repack_rom(str(self.rom), str(out), {})
        self.assertEqual(result.replaced, [])
        self.assertEqual(_hash(self.rom), _hash(out))

    def test_same_size_replacement_keeps_offset(self):
        new_font = _font([(5, _blank_bitmap())] * 40)
        out = self.root / "out.nds"
        result = nds_write.repack_rom(
            str(self.rom), str(out), {SYNTH_FONT: new_font}
        )
        self.assertEqual(result.replaced, [SYNTH_FONT])
        self.assertEqual(result.in_place, [SYNTH_FONT])
        self.assertEqual(result.relocated, [])
        before = nds.NdsRom.load(str(self.rom)).find_file(SYNTH_FONT)
        after = nds.NdsRom.load(str(out)).find_file(SYNTH_FONT)
        self.assertEqual(after.offset, before.offset)
        self.assertEqual(after.size, before.size)
        self.assertEqual(
            nds.NdsRom.load(str(out)).read_file(SYNTH_FONT), new_font
        )

    def test_smaller_fat_entry_points_to_new_end(self):
        smaller = _pak([[[0x20, 0xFFFF]]])
        out = self.root / "out.nds"
        nds_write.repack_rom(str(self.rom), str(out), {"MSG.PAK": smaller})
        rom = nds.NdsRom.load(str(out))
        record = rom.find_file("MSG.PAK")
        self.assertEqual(record.size, len(smaller))
        self.assertEqual(rom.read_file("MSG.PAK"), smaller)
        self.assertEqual(
            rom.read_file(SYNTH_FONT), self.font
        )

    def test_growth_into_padding_gap_is_allowed(self):
        # o proximo arquivo comeca depois de uma folga de 0x40 bytes
        grown = self.pak + b"\xFF" * 0x20
        out = self.root / "out.nds"
        result = nds_write.repack_rom(
            str(self.rom), str(out), {"MSG.PAK": grown}
        )
        self.assertEqual(result.replaced, ["MSG.PAK"])
        rom = nds.NdsRom.load(str(out))
        self.assertEqual(rom.read_file("MSG.PAK"), grown)
        self.assertEqual(
            rom.find_file("MSG.PAK").offset,
            nds.NdsRom.load(str(self.rom)).find_file("MSG.PAK").offset,
        )

    def test_growth_over_data_is_refused(self):
        # grava lixo na folga depois do MSG.PAK para simular area em uso
        data = bytearray(self.rom.read_bytes())
        record = nds.NdsRom.load(str(self.rom)).find_file("MSG.PAK")
        data[record.offset + record.size + 4: record.offset + record.size + 8] = b"XXXX"
        self.rom.write_bytes(bytes(data))
        grown = self.pak + b"\xFF" * 0x20
        with self.assertRaises(nds.NdsError):
            nds_write.repack_rom(
                str(self.rom), str(self.root / "out.nds"), {"MSG.PAK": grown}
            )

    def test_relocation_uses_free_area(self):
        bigger = self.font + b"\x00" * 0x200
        out = self.root / "out.nds"
        result = nds_write.repack_rom(
            str(self.rom), str(out), {SYNTH_FONT: bigger}
        )
        self.assertEqual(result.free_start % 0x200, 0)
        self.assertEqual(result.relocated, [SYNTH_FONT])
        self.assertEqual(result.in_place, [])
        rom = nds.NdsRom.load(str(out))
        record = rom.find_file(SYNTH_FONT)
        self.assertGreaterEqual(record.offset, result.free_start)
        self.assertEqual(rom.read_file(SYNTH_FONT), bigger)
        self.assertEqual(rom.read_file("MSG.PAK"), self.pak)

    def test_refuses_same_destination(self):
        with self.assertRaises(nds.NdsError):
            nds_write.repack_rom(str(self.rom), str(self.rom), {})

    def test_missing_file_is_refused(self):
        with self.assertRaises(nds.NdsError):
            nds_write.repack_rom(
                str(self.rom), str(self.root / "out.nds"), {"NAO_EXISTE": b"x"}
            )

    def test_checksum_is_recomputed(self):
        data = bytearray(self.rom.read_bytes())
        struct.pack_into("<H", data, 0x15E, 0xDEAD)
        self.rom.write_bytes(bytes(data))
        out = self.root / "out.nds"
        result = nds_write.repack_rom(
            str(self.rom), str(out), {SYNTH_FONT: _font([(3, _blank_bitmap())] * 40)}
        )
        self.assertTrue(result.checksum_updated)
        header = out.read_bytes()[:0x200]
        self.assertEqual(
            struct.unpack_from("<H", header, 0x15E)[0],
            nds_write.nitro_crc16(header[:0x15E]),
        )

    def test_rom_size_is_preserved(self):
        out = self.root / "out.nds"
        nds_write.repack_rom(
            str(self.rom), str(out), {SYNTH_FONT: _font([(3, _blank_bitmap())] * 40)}
        )
        self.assertEqual(out.stat().st_size, self.rom.stat().st_size)


@unittest.skipUnless(REAL_ROM, "TRADUTORDGAMES_NDS_ROM nao definido")
class RealRomWriteTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.rom = nds.NdsRom.load(REAL_ROM)

    def tearDown(self):
        self._tmp.cleanup()

    def test_font_and_msg_round_trip(self):
        record = self.rom.find_file(FONT_PATH)
        raw = self.rom.read(record.offset, record.size)
        self.assertEqual(nds_write.NttFont.parse(raw).build(), raw)
        msg = self.rom.find_file("MSG.PAK")
        data = self.rom.read(msg.offset, msg.size)
        self.assertEqual(nds_write.MsgDocument.parse(data).build(), data)

    def test_header_checksum_matches_rom(self):
        """No Sunburst o header grava 0x4E0F; na USA, 0xAC46."""
        header = self.rom.read(0, 0x200)
        self.assertEqual(
            struct.unpack_from("<H", header, 0x15E)[0],
            nds_write.nitro_crc16(header[:0x15E]),
        )

    def test_repack_without_changes_is_identical(self):
        out = self.root / "copy.nds"
        nds_write.repack_rom(REAL_ROM, str(out), {})
        self.assertEqual(_hash(REAL_ROM), _hash(out))

    def test_accented_slice(self):
        record = self.rom.find_file(FONT_PATH)
        font = nds_write.NttFont.parse(self.rom.read(record.offset, record.size))
        mapping = nds_write.accent_glyphs(font)
        msg = self.rom.find_file("MSG.PAK")
        document = nds_write.MsgDocument.parse(
            self.rom.read(msg.offset, msg.size), msg.offset
        )
        text = "AÇÃO: coração, pão, você."
        document.set_text(39, 0, text, mapping)
        out = self.root / "slice.nds"
        result = nds_write.repack_rom(
            REAL_ROM,
            str(out),
            {record.path: font.build(), msg.path: document.build()},
        )
        self.assertEqual(result.replaced, [record.path, msg.path])
        built = nds.NdsRom.load(str(out))
        table = dict(nds.GLYPHS)
        table.update(mapping)
        font_record = built.find_file(FONT_PATH)
        msg_record = built.find_file("MSG.PAK")
        rebuilt_font = nds_write.NttFont.parse(
            built.read(font_record.offset, font_record.size)
        )
        self.assertEqual(rebuilt_font.build(), font.build())
        rebuilt_msg = nds_write.MsgDocument.parse(
            built.read(msg_record.offset, msg_record.size), msg_record.offset
        )
        self.assertEqual(rebuilt_msg.text(39, 0, table), text)
        self.assertEqual(len(rebuilt_msg), len(document))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
