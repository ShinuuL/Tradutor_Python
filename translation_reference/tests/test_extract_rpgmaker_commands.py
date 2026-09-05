# -*- coding: utf-8 -*-
"""Extrator: comandos do RPG Maker e integridade do texto extraido.

Dois defeitos que corromperam um jogo real (Lulumachi, RPG Maker MV):

1. ``--context`` era aplicado como ``clean[:context]``, truncando o texto a
   traduzir. A interface manda 1..8 nesse parametro, entao a varredura saiu
   com fragmentos de 2 caracteres. O applier procura a origem dentro do
   arquivo, logo uma origem truncada casa DENTRO de outra palavra e corrompe
   o arquivo (``ありがとう`` virou ``wettingがとう``).

2. Todo string do JSON era extraida, inclusive ``parameters`` de comandos que
   carregam CODIGO. Um Script (355/655) traduzido vira SyntaxError no
   ``eval()`` do jogo; um Label (118) traduzido quebra o Jump (119) que
   aponta para ele; um Plugin Command (356) traduzido deixa de ser chamada.
"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS_DIR = HERE.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import extract_non_english_text as ext  # noqa: E402


def command(code, parameters):
    return {"code": code, "indent": 0, "parameters": parameters}


def leaves(document):
    return {key: value for key, value in ext.json_leaf_strings(document)}


class EventCommandScopeTests(unittest.TestCase):
    def test_display_text_commands_are_extracted(self):
        document = [
            command(401, ["こんにちは"]),
            command(405, ["流れる文字"]),
            command(102, [["はい", "いいえ"], 1]),
            command(402, [0, "はい"]),
            command(320, [1, "ルルゥ"]),
        ]

        values = set(leaves(document).values())

        self.assertEqual(
            values, {"こんにちは", "流れる文字", "はい", "いいえ", "ルルゥ"}
        )

    def test_code_bearing_commands_are_never_extracted(self):
        document = [
            command(355, ["if($gameSwitches.value(1)){  // 対象者"]),
            command(655, ['  win.x = 20; // 左から']),
            command(356, ["PA_INIT 4 10 連番 0"]),
            command(111, [12, '~$dataMap.events[1].note.indexOf("[非対象者]")']),
            command(122, [9, 9, 0, 4, '"さん"']),
            command(118, ["もどる"]),
            command(119, ["もどる"]),
            command(108, ["強化・状態アイコン不透明度255"]),
            command(408, ["Minimap show  # ミニマップを表示します。<NoMinimap>"]),
            command(205, [1, {"list": [command(45, ["$gameMap.event(1).setOpacity(0); // 透明"])]}]),
        ]

        self.assertEqual(leaves(document), {})

    def test_strings_outside_parameters_are_untouched(self):
        # Actors.json, Items.json, System.json: nome/descricao/termos ficam
        # fora de `parameters` e continuam sendo texto traduzivel.
        document = {
            "name": "ルルゥ",
            "profile": "町づくりが好き",
            "switches": ["", "スイッチ1"],
            "list": [command(356, ["PA_INIT 4 10 連番 0"])],
        }

        # json_leaf_strings entrega toda string fora de `parameters`; o filtro
        # de japones e de ruido acontece depois, em scan_json_file.
        self.assertEqual(
            set(leaves(document).values()), {"ルルゥ", "町づくりが好き", "スイッチ1", ""}
        )

    def test_a_dict_without_parameters_is_not_treated_as_a_command(self):
        # `code` textual sem `parameters` nao e comando de evento: nada e
        # bloqueado por engano.
        document = {"code": "PT-BR", "name": "コード"}

        self.assertEqual(set(leaves(document).values()), {"PT-BR", "コード"})


class ExtractedTextIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.root = HERE / "tmp_extract_commands"
        if self.root.exists():
            import shutil

            shutil.rmtree(self.root)
        (self.root / "data").mkdir(parents=True)

    def tearDown(self):
        import shutil

        shutil.rmtree(self.root, ignore_errors=True)

    def scan(self, name, payload):
        import json

        path = self.root / "data" / name
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return list(ext.scan_json_file(path, self.root, "data", 50))

    def test_extracted_text_is_never_truncated(self):
        line = "この度は【これがルルゥのまちづくりっ！製品版】をダウンロードして頂き"

        rows = self.scan("Map001.json", [command(401, [line])])

        self.assertEqual([row["text"] for row in rows], [line])

    def test_no_source_is_reduced_to_a_two_character_fragment(self):
        # Fixa o defeito exato: toda origem virava 2 caracteres, e o
        # applier substituia esse pedaco dentro de palavras maiores.
        rows = self.scan(
            "Map002.json",
            [command(401, ["ありがとうございます"]), command(401, ["この度は"])],
        )

        self.assertTrue(all(len(row["text"]) > 2 for row in rows), rows)


if __name__ == "__main__":
    unittest.main()
