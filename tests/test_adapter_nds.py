# -*- coding: utf-8 -*-
"""Testes do adapter Nintendo DS (Nitro FS + MSG.PAK).

Cobertura:
- registro do adapter e deteccao de ROM valida/invalida;
- parser FNT/FAT com FAT no formato "tamanho" e "offset final";
- parse_msg_pak com terminadores 0xFFFE/0xFFFF;
- mapa de glifos (hiragana, katakana, pontuacao, tags e placeholders);
- extracao de MSG.PAK e de rotulos ARM9 (heuristica);
- metadata e relatorio csv/jsonl/md/manifest;
- recusa de destino dentro da pasta da ROM;
- garantia de somente leitura (hash antes/depois).

Somente biblioteca padrao. Mensagens em pt-BR sem acento.
"""
import hashlib
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path

from tradutordgames.adapters import (
    EngineAdapter,
    REGISTRY,
    get_adapter,
)
from tradutordgames.adapters import nds


def _pak_with_strings(strings):
    """Monta um MSG.PAK de um grupo com as strings dadas (u16)."""
    count = len(strings)
    table_size = 4 * count
    offsets = []
    payload = b""
    for codes in strings:
        offsets.append(table_size + len(payload))
        payload += struct.pack("<%dH" % len(codes), *codes)
    group = struct.pack("<%dI" % count, *offsets) + payload
    return (
        struct.pack("<I", 1)
        + struct.pack("<II", 0x0C, len(group))
        + group
    )


def _make_rom(path, pak, arm9=b"\x00\x00\x00\x00", end_offsets=False):
    """Cria uma ROM NDS sintetica minima com um arquivo MSG.PAK."""
    header = bytearray(0x200)
    header[0:12] = b"TESTNDS".ljust(12, b"\x00")
    header[0x0C:0x10] = b"TSTJ"

    fnt_offset = 0x300
    fat_offset = 0x500
    file_offset = 0x800

    fnt = b"\x00" * 4 + struct.pack("<HH", 0, 1)
    fnt += bytes([len(nds.MSG_PAK_NAME)]) + nds.MSG_PAK_NAME.encode("ascii") + b"\x00"

    fat_value = file_offset + len(pak) if end_offsets else len(pak)
    fat = struct.pack("<II", file_offset, fat_value)

    struct.pack_into(
        "<8I",
        header,
        0x20,
        0x200,
        0x200,
        0x02000000,
        len(arm9),
        0,
        0,
        0,
        0,
    )
    struct.pack_into(
        "<4I", header, 0x40, fnt_offset, len(fnt), fat_offset, len(fat)
    )

    data = bytearray(max(file_offset + len(pak), 0x900))
    data[0:0x200] = header
    data[0x200:0x200 + len(arm9)] = arm9
    data[fnt_offset:fnt_offset + len(fnt)] = fnt
    data[fat_offset:fat_offset + len(fat)] = fat
    data[file_offset:file_offset + len(pak)] = pak
    path.write_bytes(bytes(data))
    return path


def _hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class NdsRegistryTests(unittest.TestCase):
    def test_nds_registered(self):
        adapter = get_adapter("nds")
        self.assertIsInstance(adapter, EngineAdapter)
        self.assertIn("nds", REGISTRY)


class NdsGlyphTests(unittest.TestCase):
    def test_basic_ranges(self):
        self.assertEqual(nds.decode_codes([0x00, 0x01, 0x09, 0x20, 0x39]), " 08AZ")
        self.assertEqual(nds.decode_codes([0x3A, 0x53]), "az")
        self.assertEqual(nds.decode_codes([0x54, 0x55, 0x81]), "あいん")
        self.assertEqual(nds.decode_codes([0xA5, 0xA6, 0xD2]), "アイン")
        self.assertEqual(nds.decode_codes([0x13, 0x14, 0x1C]), "。？…")

    def test_special_tags_and_unknown(self):
        self.assertEqual(nds.decode_codes([0xFFFD]), "{BR}")
        self.assertEqual(nds.decode_codes([0xFFFE]), "{END}")
        self.assertEqual(nds.decode_codes([0xFFFF]), "{TERM}")
        self.assertEqual(nds.decode_codes([0xFFE9]), "{0xFFE9}")
        self.assertEqual(nds.decode_codes([0xF6]), "{0x00F6}")

    def test_kana_tables_have_expected_sizes(self):
        # 46 base + 25 dakuten + 9 small (hiragana)
        self.assertEqual(nds.GLYPHS[0x54], "あ")
        self.assertEqual(nds.GLYPHS[0x81], "ん")
        self.assertEqual(nds.GLYPHS[0x82], "が")
        self.assertEqual(nds.GLYPHS[0x9A], "ぽ")
        self.assertEqual(nds.GLYPHS[0x9B], "ぁ")
        self.assertEqual(nds.GLYPHS[0xA3], "ょ")
        self.assertEqual(nds.GLYPHS[0xA5], "ア")
        self.assertEqual(nds.GLYPHS[0xD2], "ン")
        self.assertEqual(nds.GLYPHS[0xD3], "ヴ")
        self.assertEqual(nds.GLYPHS[0xE8], "パ")
        self.assertEqual(nds.GLYPHS[0xEC], "ポ")
        self.assertEqual(nds.GLYPHS[0xED], "ァ")
        self.assertEqual(nds.GLYPHS[0xF5], "ョ")


class NdsFixtureMixin:
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.game_dir = self.root / "game"
        self.game_dir.mkdir()
        self.pak = _pak_with_strings(
            [
                [0xB7, 0xB1, 0xB8, 0xFFFE],  # テスト
                [0x5D, 0x81, 0x69, 0x64, 0x6D, 0xFFFF],  # こんにちは
            ]
        )
        self.rom = _make_rom(self.game_dir / "game.nds", self.pak)

    def tearDown(self):
        self._tmp.cleanup()


class NdsParseTests(NdsFixtureMixin, unittest.TestCase):
    def test_nitro_fs_file_list(self):
        rom = nds.NdsRom.load(str(self.rom))
        self.assertEqual(rom.title, "TESTNDS")
        self.assertEqual(rom.gamecode, "TSTJ")
        self.assertEqual(len(rom.files), 1)
        record = rom.find_file("MSG.PAK")
        self.assertIsNotNone(record)
        self.assertEqual(record.file_id, 0)
        self.assertEqual(record.offset, 0x800)
        self.assertEqual(record.size, len(self.pak))
        self.assertFalse(rom.fat_end_offsets)

    def test_fat_end_offset_mode(self):
        rom_path = _make_rom(
            self.game_dir / "end.nds", self.pak, end_offsets=True
        )
        rom = nds.NdsRom.load(str(rom_path))
        record = rom.find_file("MSG.PAK")
        self.assertTrue(rom.fat_end_offsets)
        self.assertEqual(record.size, len(self.pak))

    def test_parse_msg_pak(self):
        rom = nds.NdsRom.load(str(self.rom))
        record = rom.find_file("MSG.PAK")
        groups = nds.parse_msg_pak(
            rom.read_file("MSG.PAK"), record.offset
        )
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0]), 2)
        first, second = groups[0]
        self.assertEqual(nds.decode_codes(first.codes), "テスト")
        self.assertEqual(nds.decode_codes(second.codes), "こんにちは")
        self.assertEqual(first.terminator, 0xFFFE)
        self.assertEqual(second.terminator, 0xFFFF)
        self.assertEqual(first.rom_offset, 0x800 + 0x0C + 8)

    def test_parse_msg_pak_rejects_truncated(self):
        with self.assertRaises(nds.NdsError):
            nds.parse_msg_pak(b"\x01\x00\x00\x00")


class NdsDetectTests(NdsFixtureMixin, unittest.TestCase):
    def test_detect_rom_file(self):
        self.assertTrue(get_adapter("nds").detect(str(self.rom)))

    def test_detect_directory(self):
        self.assertTrue(get_adapter("nds").detect(str(self.game_dir)))

    def test_detect_without_rom(self):
        empty = self.root / "empty"
        empty.mkdir()
        self.assertFalse(get_adapter("nds").detect(str(empty)))

    def test_detect_corrupt_rom(self):
        corrupt = self.game_dir / "corrupt.nds"
        corrupt.write_bytes(b"\x00" * 0x200)
        self.assertFalse(get_adapter("nds").detect(str(corrupt)))

    def test_detect_nonexistent(self):
        self.assertFalse(get_adapter("nds").detect(str(self.root / "nope")))


class NdsExtractTests(NdsFixtureMixin, unittest.TestCase):
    def test_extract_msg_entries(self):
        entries = list(get_adapter("nds").extract(str(self.rom)))
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].file, "MSG.PAK")
        self.assertEqual(entries[0].source, "テスト")
        self.assertEqual(entries[0].source_key, "nds.msg.g000.i00000")
        self.assertEqual(entries[0].category, "nds_msg_battle")
        self.assertEqual(entries[1].source, "こんにちは")
        self.assertEqual(entries[1].context["group"], 0)
        self.assertEqual(entries[1].context["index"], 1)

    def test_extract_is_read_only(self):
        before = _hash(self.rom)
        list(get_adapter("nds").extract(str(self.rom)))
        self.assertEqual(before, _hash(self.rom))

    def test_metadata(self):
        meta = get_adapter("nds").metadata(str(self.rom))
        self.assertEqual(meta["engine"], "nds")
        self.assertEqual(meta["title"], "TESTNDS")
        self.assertEqual(meta["file_count"], 1)
        self.assertEqual(meta["msg_pak"]["strings"], 2)
        self.assertEqual(meta["msg_pak"]["non_empty_strings"], 2)
        self.assertEqual(meta["msg_pak"]["unique_texts"], 2)
        self.assertEqual(meta["msg_pak"]["groups"], 1)

    def test_arm9_labels(self):
        label = [0x5D, 0x81, 0x69, 0x64, 0x6D, 0xFFFF]  # こんにちは
        arm9 = b"".join(struct.pack("<6H", *label) for _ in range(10))
        rom_path = _make_rom(self.game_dir / "arm.nds", self.pak, arm9=arm9)
        adapter = nds.NdsAdapter(include_arm9=True)
        entries = list(adapter.extract(str(rom_path)))
        msg_entries = [e for e in entries if e.category.startswith("nds_msg")]
        arm_entries = [e for e in entries if e.category == "nds_arm9_label"]
        self.assertEqual(len(msg_entries), 2)
        self.assertEqual(len(arm_entries), 10)
        self.assertEqual(arm_entries[0].source, "こんにちは")
        self.assertEqual(arm_entries[0].file, "ARM9.BIN")
        self.assertEqual(arm_entries[0].line, 0x200)

    def test_find_arm9_labels_single(self):
        arm9 = struct.pack("<6H", 0x5D, 0x81, 0x69, 0x64, 0x6D, 0xFFFF)
        found = nds.find_arm9_labels(arm9, min_cluster_runs=1)
        self.assertEqual(len(found), 1)
        self.assertEqual(nds.decode_codes(found[0][1]), "こんにちは")

    def test_find_arm9_labels_discards_sparse_binary_cluster(self):
        """Cluster com texto nao-encostado (tabela binaria) deve ser descartado."""
        real = struct.pack("<6H", 0x5D, 0x81, 0x69, 0x64, 0x6D, 0xFFFF)
        noise = struct.pack("<5H", 0x5D, 0x81, 0x00, 0x00, 0xFFFF)
        # 10 celulas reais encostadas.
        arm9 = real * 10
        # Separador grande o bastante para virar outro cluster.
        arm9 += struct.pack("<H", 0x0800) * 0x1000
        # 10 celulas de ruido separadas por 8 bytes de lixo cada.
        for _ in range(10):
            arm9 += struct.pack("<4H", 0x0800, 0x0800, 0x0800, 0x0800) + noise
        found = nds.find_arm9_labels(arm9)
        self.assertEqual(len(found), 10)
        self.assertEqual(nds.decode_codes(found[0][1]), "こんにちは")


class NdsReportTests(NdsFixtureMixin, unittest.TestCase):
    def test_write_report(self):
        out = self.root / "reports" / "nds"
        manifest = nds.write_report(str(self.rom), str(out))
        self.assertEqual(manifest["entries"], 2)
        self.assertEqual(manifest["unique_sources"], 2)
        self.assertTrue(manifest["read_only"])
        for name in (
            nds.REPORT_CSV,
            nds.REPORT_JSONL,
            nds.REPORT_SUMMARY,
            nds.REPORT_MANIFEST,
        ):
            self.assertTrue((out / name).is_file(), name)
        lines = (out / nds.REPORT_JSONL).read_text(encoding="utf-8").splitlines()
        first = json.loads(lines[0])
        self.assertEqual(first["source"], "テスト")
        self.assertEqual(first["status"], "needs_review")
        self.assertEqual(first["context"]["group"], 0)

    def test_refuses_destination_inside_rom_folder(self):
        with self.assertRaises(nds.NdsError):
            nds.write_report(str(self.rom), str(self.game_dir / "out"))

    def test_refuses_destination_above_rom_folder(self):
        with self.assertRaises(nds.NdsError):
            nds.write_report(str(self.rom), str(self.root))

    def test_refuses_non_empty_destination_without_force(self):
        out = self.root / "reports" / "nds"
        out.mkdir(parents=True)
        (out / "keep.txt").write_text("x", encoding="utf-8")
        with self.assertRaises(nds.NdsError):
            nds.write_report(str(self.rom), str(out))
        manifest = nds.write_report(str(self.rom), str(out), force=True)
        self.assertEqual(manifest["entries"], 2)
        self.assertTrue((out / "keep.txt").is_file())


REAL_ROM = os.environ.get("TRADUTORDGAMES_NDS_ROM")


@unittest.skipUnless(REAL_ROM, "TRADUTORDGAMES_NDS_ROM nao definido")
class NdsRealRomTests(unittest.TestCase):
    def test_real_rom_counts(self):
        rom = nds.NdsRom.load(REAL_ROM)
        self.assertEqual(rom.title, "DSTORY2_SUN_")
        self.assertEqual(rom.gamecode, "A3VJ")
        self.assertEqual(len(rom.files), 10902)
        record = rom.find_file("MSG.PAK")
        self.assertEqual(record.file_id, 22)
        self.assertEqual(record.offset, 0x640800)
        self.assertEqual(record.size, 0x11A8CC)
        groups = nds.parse_msg_pak(
            rom.read_file("MSG.PAK"), record.offset
        )
        strings = [item for group in groups for item in group]
        self.assertEqual(len(groups), 99)
        self.assertEqual(len(strings), 14637)
        self.assertEqual(sum(1 for item in strings if item.codes), 14545)


if __name__ == "__main__":
    unittest.main()
