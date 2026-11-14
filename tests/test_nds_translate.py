# -*- coding: utf-8 -*-
"""Testes da traducao em lote do MSG.PAK (Fase 4).

Cobertura:
- leitura do mapa JSONL (chave grupo:indice, ultima ocorrencia vence);
- exportacao das linhas de trabalho e gravacao append-only;
- validacao: tags, numero de linhas, largura em pixels, caractere sem glifo;
- aplicacao do mapa sem tocar no disco e recusa quando ha erro;
- build da ROM nova a partir de uma ROM sintetica;
- fonte do menu (``font_dg``): build completa os slots de acento;
- glifos extras (``!``) nos slots livres depois dos acentos;
- subcomandos de diagnostico ``stats``, ``kanji``, ``dupes`` e
  ``placeholders`` (somente leitura).

Somente biblioteca padrao. Mensagens em pt-BR sem acento.
"""
import contextlib
import io
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tradutordgames.adapters import nds, nds_translate, nds_write

REAL_ROM = os.environ.get("TRADUTORDGAMES_NDS_ROM")

FONT_PATH = "FONT.NTT"


# ---------------------------------------------------------------------------
# Helpers de ROM sintetica
# ---------------------------------------------------------------------------


def _bitmap(value=0):
    return bytes([(value << 4) | value] * nds_write.NTT_BITMAP_SIZE)


def _font(glyphs):
    total = nds_write.NTT_HEADER_SIZE + len(glyphs) * nds_write.NTT_GLYPH_SIZE
    out = bytearray(struct.pack("<IHH", total - 4, 8, 16))
    for advance, bitmap in glyphs:
        out.append(advance)
        out.append(0)
        out += bitmap
    return bytes(out)


def _glyph_table(advance=8):
    return [(advance, _bitmap(0)) for _ in range(0x13C + 40)]


def _pak(groups):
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


def _rom(path, files, tail_size=0x2000, tail_byte=0xFF):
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
        fat += struct.pack("<II", offsets[name], offsets[name] + len(files[name]))
    struct.pack_into("<8I", header, 0x20, 0x200, 0x200, 0x02000000, 4, 0, 0, 0, 0)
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


def _encode(text):
    return nds_write.encode_text(text)


def _sample_rom(path, pak=None):
    """ROM com fonte de 0x164 glifos e um MSG.PAK de duas strings."""
    if pak is None:
        pak = _pak([
            [_encode("こんにちは"), _encode("パタモン{BR}げんき")],
            [_encode("はい")],
        ])
    return _rom(path, {FONT_PATH: _font(_glyph_table()), nds.MSG_PAK_NAME: pak})


def _report_rom(path):
    """ROM de diagnostico: kanji repetido, tag de controle e quebra de linha."""
    pak = _pak([
        [
            _encode("こんにちは"),
            _encode("はい{0x0133}"),
            _encode("はい{0x0133}"),
            _encode("わかる{0x00F9}"),
            _encode("あ{0x013C}"),
        ],
        [
            _encode("ABC{BR}DEF"),
            _encode("はい{0x0133}"),
        ],
    ])
    return _rom(path, {FONT_PATH: _font(_glyph_table()), nds.MSG_PAK_NAME: pak})


def _placeholder_rom(path):
    """ROM com uma string de cada motivo de placeholder."""
    pak = _pak([
        [
            _encode("   "),
            _encode("{0xFFEE}"),
            _encode("50%"),
            _encode("ずかん みしよう"),
            _encode("{0xFFE9}データ みにゅうりょく0001{0xFFE9}"),
            _encode("レベル999999"),
            _encode("ああああ"),
            _encode("こんにちは"),
        ],
    ])
    return _rom(path, {FONT_PATH: _font(_glyph_table()), nds.MSG_PAK_NAME: pak})


class MapTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_load_reads_keys(self):
        path = self.dir / "map.jsonl"
        path.write_text(
            json.dumps(
                {"group": 3, "index": 5, "jp": "あ", "pt": "A", "status": "ok"},
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        entries = nds_translate.load_map(str(path))
        self.assertEqual(list(entries), [(3, 5)])
        self.assertEqual(entries[(3, 5)].pt, "A")
        self.assertEqual(entries[(3, 5)].status, "ok")

    def test_last_occurrence_wins(self):
        path = self.dir / "map.jsonl"
        records = [
            {"group": 1, "index": 2, "pt": "velho"},
            {"group": 1, "index": 2, "pt": "novo"},
        ]
        path.write_text(
            "\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8"
        )
        self.assertEqual(
            nds_translate.load_map(str(path))[(1, 2)].pt, "novo"
        )

    def test_invalid_lines_are_ignored(self):
        path = self.dir / "map.jsonl"
        path.write_text(
            "nao e json\n"
            '{"group": "x", "index": 1, "pt": "A"}\n'
            '{"group": 1, "index": 1}\n'
            '{"group": 1, "index": 2, "pt": "B"}\n',
            encoding="utf-8",
        )
        entries = nds_translate.load_map(str(path))
        self.assertEqual(list(entries), [(1, 2)])

    def test_unknown_status_falls_back_to_ok(self):
        path = self.dir / "map.jsonl"
        path.write_text(
            '{"group": 1, "index": 1, "pt": "A", "status": "zzz"}\n',
            encoding="utf-8",
        )
        self.assertEqual(
            nds_translate.load_map(str(path))[(1, 1)].status, "ok"
        )

    def test_missing_map_raises(self):
        with self.assertRaises(nds.NdsError):
            nds_translate.load_map(str(self.dir / "nada.jsonl"))

    def test_append_is_additive(self):
        path = self.dir / "map.jsonl"
        first = [nds_translate.Translation(1, 0, "あ", "A")]
        second = [nds_translate.Translation(1, 1, "い", "B")]
        nds_translate.append_translations(first, str(path))
        nds_translate.append_translations(second, str(path))
        entries = nds_translate.load_map(str(path))
        self.assertEqual(sorted(entries), [(1, 0), (1, 1)])

    def test_export_source_merges_existing(self):
        rom_path = _sample_rom(self.dir / "rom.nds")
        _rom_obj, document, _font_obj = nds_translate._load_document(
            str(rom_path), FONT_PATH
        )
        known = {(0, 1): nds_translate.Translation(0, 1, "x", "Pronto")}
        rows = nds_translate.export_source(document, [0, 1], known)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[1]["pt"], "Pronto")
        self.assertEqual(rows[0]["status"], "todo")
        self.assertEqual(rows[2]["group"], 1)

    def test_write_rows_creates_file(self):
        path = self.dir / "sub" / "work.jsonl"
        count = nds_translate.write_rows([{"group": 0, "index": 0}], str(path))
        self.assertEqual(count, 1)
        self.assertTrue(path.exists())


class CheckTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.font = nds_write.NttFont.parse(_font(_glyph_table()))
        self.advances = nds_translate.glyph_advances(
            self.font, nds_write.build_glyphs(self.font)
        )

    def tearDown(self):
        self._tmp.cleanup()

    def _check(self, source, target, **kwargs):
        return nds_translate.check_translation(
            source, target, self.advances, **kwargs
        )

    def test_approved_translation_has_no_problems(self):
        self.assertEqual(self._check("こんにちは", "Ola, Tamer"), [])

    def test_rejects_empty(self):
        self.assertIn("traducao vazia", self._check("あ", "   "))

    def test_rejects_changed_tags(self):
        problems = self._check("{0xFFEE}あ{0xFFEE}", "A")
        self.assertTrue(any("tags diferentes" in p for p in problems))

    def test_accepts_tags_in_order(self):
        self.assertEqual(self._check("{0xFFED}は", "{0xFFED} e"), [])

    def test_kanji_may_be_dropped(self):
        self.assertEqual(self._check("これ{0x0132}{0x0133}の", "mais que isso"), [])

    def test_control_tag_is_required(self):
        problems = self._check("{0x00FC}あ", "A")
        self.assertTrue(any("tags diferentes" in p for p in problems))

    def test_rejects_extra_lines(self):
        problems = self._check("あ{BR}い", "A{BR}B{BR}C")
        self.assertTrue(any("linhas demais" in p for p in problems))

    def test_allows_extra_line_when_asked(self):
        self.assertEqual(
            self._check("あ{BR}い", "A{BR}B{BR}C", max_extra_lines=1), []
        )

    def test_rejects_too_wide_line(self):
        problems = self._check("あ", "A" * 30, box_width=192)
        self.assertTrue(any("larga demais" in p for p in problems))

    def test_player_name_counts_as_placeholder(self):
        problems = self._check("あ", "{0xFFED}", box_width=40)
        self.assertTrue(any("larga demais" in p for p in problems))

    def test_rejects_unknown_char(self):
        problems = self._check("あ", "~")
        self.assertTrue(any("sem glifo" in p for p in problems))

    def test_rejects_trailing_space(self):
        problems = self._check("あ", "A ")
        self.assertTrue(any("espaco sobrando" in p for p in problems))

    def test_accepts_accented_letters(self):
        self.assertEqual(self._check("あ", "coração, pão, você, irmã"), [])


class ApplyTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.rom_path = _sample_rom(self.dir / "rom.nds")
        _rom_obj, self.document, self.font = nds_translate._load_document(
            str(self.rom_path), FONT_PATH
        )
        self.glyphs = nds_write.build_glyphs(self.font)

    def tearDown(self):
        self._tmp.cleanup()

    def test_applies_only_approved(self):
        entries = {
            (0, 0): nds_translate.Translation(0, 0, "", "Ola"),
            (0, 1): nds_translate.Translation(0, 1, "", "Oi{BR}tudo bem?"),
        }
        report = nds_translate.apply_translations(
            self.document, entries, self.font, self.glyphs
        )
        self.assertEqual(report.applied, [(0, 0)])
        self.assertEqual(len(report.problems), 1)
        rebuilt = nds_write.MsgDocument.parse(self.document.build())
        self.assertEqual(rebuilt.text(0, 0), "Ola")
        self.assertEqual(rebuilt.text(0, 1), "パタモン{BR}げんき")
        self.assertTrue(self.document.changed())

    def test_skip_keeps_japanese(self):
        entries = {(1, 0): nds_translate.Translation(1, 0, "", "Sim", "skip")}
        report = nds_translate.apply_translations(
            self.document, entries, self.font, self.glyphs
        )
        self.assertEqual(report.skipped, [(1, 0)])
        self.assertFalse(self.document.changed())
        self.assertEqual(self.document.text(1, 0), "はい")

    def test_unknown_pair_is_reported(self):
        entries = {(9, 9): nds_translate.Translation(9, 9, "", "Nada")}
        report = nds_translate.apply_translations(
            self.document, entries, self.font, self.glyphs
        )
        self.assertEqual(report.unknown, [(9, 9)])
        self.assertFalse(report.ok)

    def test_build_rom_writes_new_file(self):
        entries = {(0, 0): nds_translate.Translation(0, 0, "", "Ola, Tamer")}
        before = Path(self.rom_path).read_bytes()
        out = self.dir / "traduzida.nds"
        result, report, _glyphs = nds_translate.build_rom(
            str(self.rom_path), str(out), entries, font_path=FONT_PATH
        )
        self.assertIsNotNone(result)
        self.assertEqual(len(report.applied), 1)
        self.assertEqual(Path(self.rom_path).read_bytes(), before)
        self.assertTrue(out.exists())

        rom = nds.NdsRom.load(str(out))
        record = rom.find_file(nds.MSG_PAK_NAME)
        rebuilt = nds_write.MsgDocument.parse(rom.read(record.offset, record.size))
        self.assertEqual(rebuilt.text(0, 0), "Ola, Tamer")
        self.assertEqual(rebuilt.text(0, 1), "パタモン{BR}げんき")

    def test_build_aborts_on_error(self):
        entries = {(0, 0): nds_translate.Translation(0, 0, "", "~")}
        out = self.dir / "nao_deve_existir.nds"
        result, report, _glyphs = nds_translate.build_rom(
            str(self.rom_path), str(out), entries, font_path=FONT_PATH
        )
        self.assertIsNone(result)
        self.assertFalse(out.exists())
        self.assertEqual(len(report.problems), 1)

    def test_coverage_counts_applied(self):
        entries = {
            (0, 0): nds_translate.Translation(0, 0, "", "Ola"),
            (1, 0): nds_translate.Translation(1, 0, "", "Sim"),
        }
        report = nds_translate.apply_translations(
            self.document, entries, self.font, self.glyphs
        )
        rows = nds_translate.coverage(self.document, report.applied)
        self.assertEqual(rows[0], (0, 1, 2))
        self.assertEqual(rows[1], (1, 1, 1))


class ReportTests(unittest.TestCase):
    """Subcomandos de diagnostico: stats, kanji, dupes e placeholders."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.rom_path = _report_rom(self.dir / "rom.nds")
        _rom_obj, self.document, font = nds_translate._load_document(
            str(self.rom_path), FONT_PATH
        )
        self.advances = nds_translate.glyph_advances(
            font, nds_write.build_glyphs(font)
        )

    def tearDown(self):
        self._tmp.cleanup()

    def _run(self, *argv):
        """Roda a CLI usando a fonte do fixture (o jogo usa outro caminho)."""
        load = nds_translate._load_document
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            with mock.patch.object(
                nds_translate,
                "_load_document",
                lambda path, font_path=None: load(path, font_path or FONT_PATH),
            ):
                code = nds_translate.main(list(argv))
        return code, buffer.getvalue()

    def _placeholders(self, pattern=None):
        rom_path = _placeholder_rom(self.dir / "placeholders.nds")
        _rom_obj, document, _font = nds_translate._load_document(
            str(rom_path), FONT_PATH
        )
        records = nds_translate.find_placeholders(document, pattern)
        return records, rom_path

    def test_stats_totals(self):
        report = nds_translate.stats_report(self.document, self.advances)
        totals = report["totais"]
        self.assertEqual(totals["strings"], 7)
        self.assertEqual(totals["unicas"], 5)
        self.assertEqual(totals["todo"], 7)
        self.assertEqual(totals["kanji"], 4)
        self.assertEqual(totals["tags"], 2)
        self.assertEqual(report["grupos"][0]["strings"], 5)
        self.assertEqual(report["grupos"][0]["unicas"], 4)
        self.assertEqual(report["grupos"][0]["px_max"], 72)

    def test_stats_counts_status(self):
        entries = {
            (0, 0): nds_translate.Translation(0, 0, "", "Ola", "ok"),
            (0, 1): nds_translate.Translation(0, 1, "", "Sim", "review"),
            (1, 0): nds_translate.Translation(1, 0, "", "", "skip"),
        }
        totals = nds_translate.stats_report(
            self.document, self.advances, entries
        )["totais"]
        self.assertEqual(totals["ok"], 1)
        self.assertEqual(totals["review"], 1)
        self.assertEqual(totals["skip"], 1)
        self.assertEqual(totals["todo"], 4)
        self.assertEqual(totals["cobertura"], 28.6)

    def test_stats_cli_writes_json(self):
        out = self.dir / "stats.json"
        code, stdout = self._run("stats", "--rom", str(self.rom_path), "--out", str(out))
        self.assertEqual(code, 0)
        self.assertIn("stats gravado", stdout)
        self.assertEqual(
            json.loads(out.read_text(encoding="utf-8"))["totais"]["strings"], 7
        )

    def test_stats_cli_exit_1_on_missing_rom(self):
        code, _stdout = self._run("stats", "--rom", str(self.dir / "naoexiste.nds"))
        self.assertEqual(code, 1)

    def test_stats_cli_exit_1_on_bad_groups(self):
        code, _stdout = self._run(
            "kanji", "--rom", str(self.rom_path), "--groups", "abc"
        )
        self.assertEqual(code, 1)

    def test_build_cli_error_is_message_not_traceback(self):
        code, stdout = self._run(
            "build",
            "--rom",
            str(self.rom_path),
            "--map",
            str(self.dir / "naoexiste.jsonl"),
            "--out",
            str(self.dir / "saida.nds"),
        )
        self.assertEqual(code, 1)
        self.assertIn("mapa de traducao nao encontrado", stdout)

    def test_kanji_counts_only_kanji_range(self):
        records = nds_translate.kanji_report(self.document)
        codes = {record["code"]: record["ocorrencias"] for record in records}
        self.assertEqual(codes, {"0x0133": 3, "0x00F9": 1})
        self.assertNotIn("0x013C", codes)
        self.assertEqual([record["code"] for record in records], ["0x0133", "0x00F9"])
        self.assertEqual(records[0]["strings"], 3)
        self.assertEqual(records[0]["grupos"], [0, 1])
        self.assertEqual(records[0]["exemplos"][0]["index"], 1)

    def test_kanji_min_and_contexts(self):
        self.assertEqual(nds_translate.kanji_report(self.document, minimum=4), [])
        records = nds_translate.kanji_report(self.document, contexts=1)
        self.assertEqual(len(records[0]["exemplos"]), 1)

    def test_dupes_cluster(self):
        records = nds_translate.find_duplicates(self.document)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["jp"], "はい{0x0133}")
        self.assertEqual(records[0]["count"], 3)
        self.assertEqual(records[0]["keys"], [[0, 1], [0, 2], [1, 1]])
        self.assertEqual(records[0]["sugestao"], "")
        self.assertEqual(nds_translate.find_duplicates(self.document, minimum=4), [])

        out = self.dir / "dupes.jsonl"
        code, _stdout = self._run(
            "dupes", "--rom", str(self.rom_path), "--min", "4", "--out", str(out)
        )
        self.assertEqual(code, 0)
        self.assertEqual(out.read_text(encoding="utf-8"), "")

    def test_dupes_suggestion_from_map(self):
        entries = {
            (0, 1): nds_translate.Translation(0, 1, "", "ignorado", "skip"),
            (0, 2): nds_translate.Translation(0, 2, "", "Sim!", "review"),
        }
        records = nds_translate.find_duplicates(self.document, entries)
        self.assertEqual(records[0]["sugestao"], "Sim!")
        self.assertEqual(records[0]["sugestao_de"], [0, 2])

    def test_placeholders_motives(self):
        records, _rom_path = self._placeholders()
        self.assertEqual(
            [(record["index"], record["motivo"]) for record in records],
            [
                (0, "vazio"),
                (1, "so_tags"),
                (2, "so_digitos"),
                (3, "enca_nao_usada"),
                (4, "entrada_dados"),
                (6, "repeticao"),
            ],
        )

    def test_placeholders_custom_pattern(self):
        records, _rom_path = self._placeholders("^こんにちは$")
        self.assertEqual(
            [(record["index"], record["motivo"]) for record in records][-1],
            (7, "custom"),
        )
        self.assertEqual(len(records), 7)

    def test_emit_skip_writes_separate_file(self):
        _records, rom_path = self._placeholders()
        map_path = self.dir / "ptbr.jsonl"
        map_path.write_text(
            '{"group": 0, "index": 0, "pt": "x", "status": "ok"}\n',
            encoding="utf-8",
        )
        before = map_path.read_bytes()
        out = self.dir / "placeholders.csv"
        skip = self.dir / "skip.jsonl"
        code, stdout = self._run(
            "placeholders",
            "--rom",
            str(rom_path),
            "--out",
            str(out),
            "--emit-skip",
            str(skip),
        )
        self.assertEqual(code, 0)
        self.assertIn("6 strings suspeitas", stdout)
        self.assertIn(
            "group,index,motivo,texto", out.read_text(encoding="utf-8")
        )
        rows = [
            json.loads(line)
            for line in skip.read_text(encoding="utf-8").splitlines()
            if line
        ]
        self.assertEqual(len(rows), 6)
        self.assertEqual(
            rows[0],
            {"group": 0, "index": 0, "jp": "   ", "pt": "", "status": "skip"},
        )
        self.assertEqual(map_path.read_bytes(), before)


class ExtraGlyphTests(unittest.TestCase):
    def setUp(self):
        self.font = nds_write.NttFont.parse(_font(_glyph_table()))

    def test_exclamation_goes_after_accents(self):
        mapping = nds_write.extra_glyphs(self.font)
        self.assertEqual(list(mapping.values()), ["!"])
        self.assertEqual(
            list(mapping),
            [nds_write.ACCENT_BASE_CODE + len(nds_write.ACCENTED_CHARS)],
        )
        self.assertEqual(
            list(mapping)[0], nds_write.EXTRA_BASE_CODE
        )

    def test_exclamation_has_ink_and_advance(self):
        nds_write.extra_glyphs(self.font)
        glyph = self.font.glyph(nds_write.EXTRA_BASE_CODE)
        self.assertEqual(glyph.advance, 5)
        self.assertTrue(any(glyph.pixel(x, y) for y in range(16) for x in range(8)))

    def test_build_glyphs_includes_accents_and_extra(self):
        glyphs = nds_write.build_glyphs(self.font)
        self.assertEqual(len(glyphs), len(nds_write.ACCENTED_CHARS) + 1)
        self.assertIn("ã", glyphs.values())
        self.assertIn("!", glyphs.values())

    def test_font_round_trip_after_extra(self):
        nds_write.build_glyphs(self.font)
        rebuilt = self.font.build()
        self.assertEqual(nds_write.NttFont.parse(rebuilt).build(), rebuilt)

    def test_encode_uses_exclamation(self):
        glyphs = nds_write.build_glyphs(self.font)
        codes = nds_write.encode_text("Vamos!", glyphs)
        self.assertEqual(codes[-1], nds_write.EXTRA_BASE_CODE)


class ExtendFontTests(unittest.TestCase):
    """``extend_font``: preenche ate 343 e recusa apagar glifo real."""

    def test_font_with_more_than_extended_count_is_untouched(self):
        font = nds_write.NttFont.parse(_font(_glyph_table()))
        before = len(font)
        self.assertGreater(before, nds_write.EXTENDED_GLYPH_COUNT)
        mapping = nds_write.extend_font(font)
        self.assertEqual(len(font), before)
        self.assertEqual(
            len(mapping), len(nds_write.ACCENTED_CHARS) + len(nds_write.EXTRA_GLYPHS)
        )

    def test_short_font_is_padded_to_extended_count(self):
        font = nds_write.NttFont.parse(_font(_glyph_table()[:0x140]))
        nds_write.extend_font(font)
        self.assertEqual(len(font), nds_write.EXTENDED_GLYPH_COUNT)

    def test_real_glyph_in_accent_slot_refuses_overwrite(self):
        glyphs = [(8, _bitmap(2)) for _ in range(0x140)]
        glyphs[nds_write.ACCENT_BASE_CODE] = (6, _bitmap(4))
        font = nds_write.NttFont.parse(_font(glyphs))
        with self.assertRaises(nds.NdsError) as ctx:
            nds_write.extend_font(font, require_base=True)
        self.assertIn("0x013C", str(ctx.exception))
        # Nada foi gravado: o glifo real continua no lugar.
        self.assertEqual(font.glyph(nds_write.ACCENT_BASE_CODE).advance, 6)


class MenuFontTests(unittest.TestCase):
    """Fonte do menu (``font_dg``): 320 glifos e sem os slots de acento."""

    MENU_PATH = "MENU.NTT"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _ink_table(self, size):
        # Toda celula com tinta garante que as letras base existem; a fonte
        # real do menu tem ASCII e nao tem 0x13C..0x156.
        return [(8, _bitmap(2)) for _ in range(size)]

    def _rom(self, menu_glyphs):
        return _rom(
            self.dir / "rom.nds",
            {
                FONT_PATH: _font(_glyph_table()),
                self.MENU_PATH: _font(menu_glyphs),
                nds.MSG_PAK_NAME: _pak([[_encode("こんにちは")]]),
            },
            tail_size=0x20000,
        )

    def test_build_extends_menu_font(self):
        rom_path = self._rom(self._ink_table(0x140))
        entries = {(0, 0): nds_translate.Translation(0, 0, "", "Ola, Tamer")}
        out = self.dir / "menu.nds"
        result, report, _glyphs = nds_translate.build_rom(
            str(rom_path),
            str(out),
            entries,
            font_path=FONT_PATH,
            menu_font_path=self.MENU_PATH,
        )
        self.assertIsNotNone(result)
        self.assertEqual(len(report.applied), 1)
        self.assertIn(self.MENU_PATH, result.replaced)

        rebuilt = nds.NdsRom.load(str(out))
        record = rebuilt.find_file(self.MENU_PATH)
        menu_font = nds_write.NttFont.parse(
            rebuilt.read(record.offset, record.size)
        )
        self.assertEqual(len(menu_font), nds_write.EXTENDED_GLYPH_COUNT)
        glyph = menu_font.glyph(nds_write.ACCENT_BASE_CODE)
        self.assertTrue(
            any(glyph.pixel(x, y) for y in range(16) for x in range(8))
        )

    def test_menu_font_without_base_fails_clearly(self):
        rom_path = self._rom(_glyph_table()[:0x140])
        entries = {(0, 0): nds_translate.Translation(0, 0, "", "Ola")}
        with self.assertRaises(nds.NdsError) as ctx:
            nds_translate.build_rom(
                str(rom_path),
                str(self.dir / "sem_base.nds"),
                entries,
                font_path=FONT_PATH,
                menu_font_path=self.MENU_PATH,
            )
        self.assertIn("glifo base", str(ctx.exception))

    def test_rom_without_menu_font_still_builds(self):
        rom_path = _sample_rom(self.dir / "sem_menu.nds")
        entries = {(0, 0): nds_translate.Translation(0, 0, "", "Ola")}
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            result, _report, _glyphs = nds_translate.build_rom(
                str(rom_path),
                str(self.dir / "saida.nds"),
                entries,
                font_path=FONT_PATH,
            )
        self.assertIsNotNone(result)
        self.assertNotIn(self.MENU_PATH, result.replaced)
        self.assertIn("fonte do menu nao encontrada", err.getvalue())

    def test_menu_font_without_change_is_not_repacked(self):
        # Fonte ja estendida: build_rom nao pode incluir bytes identicos no
        # repack (isso forcaria realocacao sem necessidade).
        font = nds_write.NttFont.parse(_font(self._ink_table(0x140)))
        nds_write.extend_font(font, require_base=True)
        rom_path = self.dir / "rom_pronta.nds"
        _rom(
            rom_path,
            {
                FONT_PATH: _font(_glyph_table()),
                self.MENU_PATH: font.build(),
                nds.MSG_PAK_NAME: _pak([[_encode("こんにちは")]]),
            },
            tail_size=0x20000,
        )
        entries = {(0, 0): nds_translate.Translation(0, 0, "", "Ola")}
        result, report, _glyphs = nds_translate.build_rom(
            str(rom_path),
            str(self.dir / "saida.nds"),
            entries,
            font_path=FONT_PATH,
            menu_font_path=self.MENU_PATH,
        )
        self.assertIsNotNone(result)
        self.assertEqual(len(report.applied), 1)
        self.assertNotIn(self.MENU_PATH, result.replaced)


@unittest.skipUnless(REAL_ROM, "defina TRADUTORDGAMES_NDS_ROM")
class RealRomTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_check_and_build_on_real_rom(self):
        rom = nds.NdsRom.load(REAL_ROM)
        record = rom.find_file(nds.MSG_PAK_NAME)
        document = nds_write.MsgDocument.parse(rom.read(record.offset, record.size))
        source = document.text(39, 0)
        self.assertTrue(source)

        entries = {
            (39, 0): nds_translate.Translation(39, 0, source, "{0xFFED}: Teste")
        }
        out = self.dir / "real.nds"
        result, report, _glyphs = nds_translate.build_rom(
            REAL_ROM, str(out), entries
        )
        self.assertIsNotNone(result)
        self.assertEqual(len(report.applied), 1)

        rebuilt_rom = nds.NdsRom.load(str(out))
        rebuilt_record = rebuilt_rom.find_file(nds.MSG_PAK_NAME)
        rebuilt = nds_write.MsgDocument.parse(
            rebuilt_rom.read(rebuilt_record.offset, rebuilt_record.size)
        )
        self.assertEqual(rebuilt.text(39, 0), "{0xFFED}: Teste")

    def test_stats_on_real_rom(self):
        _rom, document, font = nds_translate._load_document(REAL_ROM)
        advances = nds_translate.glyph_advances(font, nds_write.build_glyphs(font))
        totals = nds_translate.stats_report(document, advances)["totais"]
        self.assertEqual(totals["strings"], 14545)
        self.assertEqual(totals["unicas"], 11909)

    def test_kanji_on_real_rom(self):
        _rom, document, _font = nds_translate._load_document(REAL_ROM)
        records = nds_translate.kanji_report(document)
        self.assertEqual(len(records), 48)
