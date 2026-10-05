# -*- coding: utf-8 -*-
"""Testes offline dos subcomandos protegidos apply/restore (unittest, stdlib).

Cobertura exigida pela Fase 2 + endurecimento autorizado:
- apply sem --i-approve-write-game-files => exit 3 e nenhuma escrita;
- apply com a flag => .bak byte-identico ao original + applied_manifest.json
  valido gravado ANTES da primeira escrita no jogo;
- restore devolve o sha256 original e preserva o .bak;
- reaplicacao IDEMPOTENTE com .bak orfao e jogo intacto: reaplica mantendo
  o .bak original byte-identico, written > 0, manifesto sem duplicar entrada;
- PROTECAO: jogo modificado externamente desde o backup => aquele arquivo
  e abortado com nota clara, sem escrita nele, .bak preservado;
- exit code 4 quando written == 0 e houve abortos por protecao;
- .bak orfao sem manifesto: registro recriado com o hash do proprio .bak.
"""
import hashlib
import json
import shutil
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS_DIR = HERE.parent / "scripts"
LIB_DIR = SCRIPTS_DIR / "lib"
for extra in (str(SCRIPTS_DIR), str(LIB_DIR)):
    if extra not in sys.path:
        sys.path.insert(0, extra)

import translate_game_text as tcli  # noqa: E402

WORK = HERE / "tmp_apply"


def sha256_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def snapshot(root):
    base = Path(root)
    if not base.exists():
        return {}
    return {
        str(p.relative_to(base)).replace("\\", "/"): sha256_of(p)
        for p in sorted(base.rglob("*"))
        if p.is_file()
    }


def approved_snapshot_args(translated_dir):
    snapshot_dir = WORK / "approved_files"
    for rel in ("data/Items.json", "txt/story.txt"):
        destination = snapshot_dir.joinpath(*rel.split("/"))
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(translated_dir.joinpath(*rel.split("/")).read_bytes())
    manifest = {
        "schemaVersion": 1,
        "files": [
            {
                "relativePath": "data/Items.json",
                "sha256": sha256_of(snapshot_dir / "data" / "Items.json"),
            },
            {
                "relativePath": "txt/story.txt",
                "sha256": sha256_of(snapshot_dir / "txt" / "story.txt"),
            },
        ],
    }
    manifest_bytes = json.dumps(
        manifest, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    manifest_path = WORK / "approved_snapshot.json"
    manifest_path.write_bytes(manifest_bytes)
    return (
        snapshot_dir,
        [
            "--approved-snapshot-manifest",
            str(manifest_path),
            "--approved-snapshot-hash",
            hashlib.sha256(manifest_bytes).hexdigest(),
        ],
    )


def approved_restore_args(manifest_path):
    source_manifest_bytes = manifest_path.read_bytes()
    source_manifest = json.loads(source_manifest_bytes.decode("utf-8"))
    snapshots_dir = WORK / "restore_snapshots"
    snapshot_id = "restore-test-token"
    snapshot_dir = snapshots_dir / snapshot_id
    files = []
    for entry in source_manifest["entries"]:
        rel = entry["file"]
        backup_relative = "backups/" + rel
        destination = snapshot_dir.joinpath(*backup_relative.split("/"))
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(Path(entry["bak"]).read_bytes())
        files.append(
            {
                "relativePath": rel,
                "backupRelativePath": backup_relative,
                "sha256": entry["sha256_before"],
            }
        )
    sealed_manifest = {
        "schemaVersion": 1,
        "sourceManifestSha256": hashlib.sha256(source_manifest_bytes).hexdigest(),
        "gameRoot": str(Path(source_manifest["game_root"]).resolve()),
        "files": files,
    }
    sealed_bytes = json.dumps(
        sealed_manifest, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    sealed_path = snapshots_dir / (snapshot_id + ".manifest.json")
    sealed_path.write_bytes(sealed_bytes)
    return snapshot_dir, [
        "--approved-snapshot-manifest",
        str(sealed_path),
        "--approved-snapshot-hash",
        hashlib.sha256(sealed_bytes).hexdigest(),
    ]


class FakeEngine:
    def __init__(self, mapping):
        self.mapping = dict(mapping)
        self.calls = []

    def translate_batch(self, texts):
        self.calls.append(list(texts))
        return [self.mapping[t] for t in texts]


def make_row(item_id, rel_file, line, text, encoding="utf-8-sig", source_key=""):
    ext = "." + rel_file.rsplit(".", 1)[-1].lower()
    return {
        "item_id": item_id,
        "batch": "B0001",
        "root": str(WORK / "game"),
        "file": rel_file,
        "line": line,
        "extension": ext,
        "encoding": encoding,
        "reason": "kana",
        "category": "generic_text",
        "priority": 50,
        "source_key": source_key,
        "occurrences": 1,
        "text": text,
    }


class ApplyRestoreTests(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(WORK, ignore_errors=True)
        (WORK / "game" / "txt").mkdir(parents=True)
        (WORK / "game" / "data").mkdir(parents=True)
        self.story_original = "# Titulo\nこれはテストです。\nFim.\n".encode("utf-8")
        (WORK / "game" / "txt" / "story.txt").write_bytes(self.story_original)
        self.items_original = (
            '[{"id":1,"name":"やくそう"}]\n'.encode("utf-8")
        )
        (WORK / "game" / "data" / "Items.json").write_bytes(self.items_original)

        rows = [
            make_row("T000001", "txt/story.txt", 2, "これはテストです。"),
            make_row("T000002", "data/Items.json", 0, "やくそう", source_key="$[0].name"),
        ]
        scan = WORK / "scan.jsonl"
        with open(scan, "w", encoding="utf-8", newline="\n") as fh:
            for row in rows:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")

        engine = FakeEngine(
            {"これはテストです。": "This is a test.", "やくそう": "Herb"}
        )
        self.out_dir = WORK / "translated"
        tcli.run_translate(
            scan_path=scan,
            out_dir=self.out_dir,
            tm_path=None,
            engine=engine,
            dry_run=False,
        )
        self.assertTrue((self.out_dir / "txt" / "story.txt").exists())
        self.assertTrue((self.out_dir / "data" / "Items.json").exists())

        self.game_root = WORK / "game"
        self.manifest_path = self.out_dir / "applied_manifest.json"
        self.pristine_snapshot = snapshot(self.game_root)

    def tearDown(self):
        shutil.rmtree(WORK, ignore_errors=True)

    # ------------------------------------------------------------------

    def test_apply_without_flag_writes_nothing(self):
        before_out = snapshot(self.out_dir)
        code = tcli.main(
            [
                "apply",
                "--translated-dir",
                str(self.out_dir),
                "--game-root",
                str(self.game_root),
            ]
        )
        self.assertEqual(code, 3)
        self.assertEqual(snapshot(self.game_root), self.pristine_snapshot)
        self.assertEqual(snapshot(self.out_dir), before_out)
        self.assertFalse(self.manifest_path.exists())

    def test_approved_snapshot_applies_only_the_verified_files(self):
        approved_dir, approved_args = approved_snapshot_args(self.out_dir)
        approved_story = (approved_dir / "txt" / "story.txt").read_bytes()
        approved_items = (approved_dir / "data" / "Items.json").read_bytes()

        code = tcli.main(
            [
                "apply",
                "--translated-dir",
                str(approved_dir),
                "--game-root",
                str(self.game_root),
                *approved_args,
                "--i-approve-write-game-files",
            ]
        )

        self.assertEqual(code, 0)
        self.assertEqual(
            (self.game_root / "txt" / "story.txt").read_bytes(), approved_story
        )
        self.assertEqual(
            (self.game_root / "data" / "Items.json").read_bytes(), approved_items
        )

    def test_approved_snapshot_ignores_the_reports_that_live_in_the_translated_directory(self):
        """O Rust exclui os tres relatorios do manifesto do snapshot, mas o
        apply comparava o manifesto contra TODO arquivo da pasta traduzida.
        Como a pasta real sempre guarda translation_report.csv/.md ao lado
        das copias, todo apply de verdade morria em "arquivos extras ou
        ausentes" antes de escrever. As fixtures nao pegavam porque montavam
        um diretorio limpo que o aplicativo nunca produz.
        """
        approved_dir, approved_args = approved_snapshot_args(self.out_dir)
        approved_story = (approved_dir / "txt" / "story.txt").read_bytes()
        approved_items = (approved_dir / "data" / "Items.json").read_bytes()
        # O manifesto ja foi selado acima, listando so os dois arquivos de
        # jogo; agora a pasta recebe os relatorios, como no uso real.
        (approved_dir / tcli.REPORT_CSV).write_text(
            "item_id,status\n1,llm\n", encoding="utf-8-sig"
        )
        (approved_dir / tcli.REPORT_MD).write_text("# relatorio\n", encoding="utf-8")

        code = tcli.main(
            [
                "apply",
                "--translated-dir",
                str(approved_dir),
                "--game-root",
                str(self.game_root),
                *approved_args,
                "--i-approve-write-game-files",
            ]
        )

        self.assertEqual(code, 0)
        self.assertEqual(
            (self.game_root / "txt" / "story.txt").read_bytes(), approved_story
        )
        self.assertEqual(
            (self.game_root / "data" / "Items.json").read_bytes(), approved_items
        )
        # Os relatorios sao artefatos nossos: nunca entram no jogo.
        self.assertFalse((self.game_root / tcli.REPORT_CSV).exists())
        self.assertFalse((self.game_root / tcli.REPORT_MD).exists())

    def test_apply_never_copies_pipeline_workspace_into_the_game(self):
        """Pastas de trabalho (_mcp_chunks) e relatorios aninhados ficam de fora.

        Sem esta exclusao o apply tratava cada .jsonl de chunk como payload e
        tentava gravá-lo dentro da arvore do jogo, pollundo a instalacao com
        prompts e partes de traducao.
        """
        chunks = self.out_dir / "_mcp_chunks"
        (chunks / "_parts" / "chunk_1").mkdir(parents=True)
        (chunks / "chunk_0000_0019.jsonl").write_text('{"item_id":"T1"}\n', encoding="utf-8")
        (chunks / "_parts" / "chunk_1" / "part_00.jsonl").write_text("{}\n", encoding="utf-8")
        (chunks / "_control").mkdir()
        (chunks / "_control" / "worker_base.md").write_text("# base\n", encoding="utf-8")
        # Relatorio aninhado: o filtro antigo so pegava a raiz da pasta.
        (self.out_dir / "data" / "nested").mkdir(parents=True)
        (self.out_dir / "data" / "nested" / tcli.REPORT_CSV).write_text(
            "item_id,status\n1,llm\n", encoding="utf-8-sig"
        )

        buffer = StringIO()
        with redirect_stdout(buffer):
            code = tcli.main(
                [
                    "apply",
                    "--translated-dir",
                    str(self.out_dir),
                    "--game-root",
                    str(self.game_root),
                    "--i-approve-write-game-files",
                ]
            )
        output = buffer.getvalue()

        self.assertEqual(code, 0)
        self.assertIn("Aplicados: 2", output)
        # Nenhum artefato do pipeline entrou no jogo.
        self.assertFalse((self.game_root / "_mcp_chunks").exists())
        self.assertFalse((self.game_root / "data" / "nested").exists())
        self.assertIn("sem original: 0", output)

    def test_approved_snapshot_keeps_verified_bytes_if_a_file_changes_after_validation(self):
        approved_dir, approved_args = approved_snapshot_args(self.out_dir)
        approved_story = (approved_dir / "txt" / "story.txt").read_bytes()
        atomic_write = tcli._atomic_write_text

        def mutate_snapshot_then_write_manifest(path, text):
            (approved_dir / "txt" / "story.txt").write_bytes(b"attacker bytes")
            atomic_write(path, text)

        with mock.patch.object(
            tcli,
            "_atomic_write_text",
            side_effect=mutate_snapshot_then_write_manifest,
        ):
            code = tcli.main(
                [
                    "apply",
                    "--translated-dir",
                    str(approved_dir),
                    "--game-root",
                    str(self.game_root),
                    *approved_args,
                    "--i-approve-write-game-files",
                ]
            )

        self.assertEqual(code, 0)
        self.assertEqual(
            (self.game_root / "txt" / "story.txt").read_bytes(), approved_story
        )

    def test_approved_snapshot_rejects_an_injected_file_before_game_writes(self):
        approved_dir, approved_args = approved_snapshot_args(self.out_dir)
        (approved_dir / "injected.txt").write_bytes(b"not approved")

        code = tcli.main(
            [
                "apply",
                "--translated-dir",
                str(approved_dir),
                "--game-root",
                str(self.game_root),
                *approved_args,
                "--i-approve-write-game-files",
            ]
        )

        self.assertEqual(code, 2)
        self.assertEqual(snapshot(self.game_root), self.pristine_snapshot)
        self.assertFalse((approved_dir / tcli.MANIFEST_NAME).exists())

    def test_approved_snapshot_rejects_a_substituted_file_before_game_writes(self):
        approved_dir, approved_args = approved_snapshot_args(self.out_dir)
        (approved_dir / "txt" / "story.txt").write_bytes(b"attacker bytes")

        code = tcli.main(
            [
                "apply",
                "--translated-dir",
                str(approved_dir),
                "--game-root",
                str(self.game_root),
                *approved_args,
                "--i-approve-write-game-files",
            ]
        )

        self.assertEqual(code, 2)
        self.assertEqual(snapshot(self.game_root), self.pristine_snapshot)
        self.assertFalse((approved_dir / tcli.MANIFEST_NAME).exists())

    def test_approved_snapshot_rejects_a_missing_file_before_game_writes(self):
        approved_dir, approved_args = approved_snapshot_args(self.out_dir)
        (approved_dir / "data" / "Items.json").unlink()

        code = tcli.main(
            [
                "apply",
                "--translated-dir",
                str(approved_dir),
                "--game-root",
                str(self.game_root),
                *approved_args,
                "--i-approve-write-game-files",
            ]
        )

        self.assertEqual(code, 2)
        self.assertEqual(snapshot(self.game_root), self.pristine_snapshot)
        self.assertFalse((approved_dir / tcli.MANIFEST_NAME).exists())

    def test_apply_creates_identical_bak_and_valid_manifest_before_write(self):
        buffer = StringIO()
        with redirect_stdout(buffer):
            code = tcli.main(
                [
                    "apply",
                    "--translated-dir",
                    str(self.out_dir),
                    "--game-root",
                    str(self.game_root),
                    "--i-approve-write-game-files",
                ]
            )
        self.assertEqual(code, 0)

        bak_story = self.game_root / "txt" / "story.txt.bak"
        bak_items = self.game_root / "data" / "Items.json.bak"
        self.assertTrue(bak_story.is_file())
        self.assertTrue(bak_items.is_file())
        self.assertEqual(bak_story.read_bytes(), self.story_original)
        self.assertEqual(bak_items.read_bytes(), self.items_original)

        # originais agora contem o conteudo traduzido
        self.assertEqual(
            (self.game_root / "txt" / "story.txt").read_bytes(),
            (self.out_dir / "txt" / "story.txt").read_bytes(),
        )

        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        self.assertIn("created", manifest)
        entries = {e["file"]: e for e in manifest["entries"]}
        self.assertEqual(sorted(entries), ["data/Items.json", "txt/story.txt"])
        for rel, entry in entries.items():
            self.assertTrue(entry["bak"].endswith(".bak"))
            self.assertIn("ts", entry)
            original_pristine = {
                "txt/story.txt": self.story_original,
                "data/Items.json": self.items_original,
            }[rel]
            self.assertEqual(entry["sha256_before"], hashlib.sha256(original_pristine).hexdigest())
            self.assertEqual(entry["bak"], str(self.game_root.joinpath(*rel.split("/"))) + ".bak")

    def test_restore_returns_original_sha256_and_keeps_bak(self):
        tcli.main(
            [
                "apply",
                "--translated-dir",
                str(self.out_dir),
                "--game-root",
                str(self.game_root),
                "--i-approve-write-game-files",
            ]
        )
        manifest_before = json.loads(self.manifest_path.read_text(encoding="utf-8"))

        buffer = StringIO()
        with redirect_stdout(buffer):
            code = tcli.main(["restore", "--manifest", str(self.manifest_path)])
        self.assertEqual(code, 0)

        self.assertEqual((self.game_root / "txt" / "story.txt").read_bytes(), self.story_original)
        self.assertEqual((self.game_root / "data" / "Items.json").read_bytes(), self.items_original)

        manifest_after = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        restored = {r["file"]: r for r in manifest_after["restored"]}
        self.assertEqual(sorted(restored), ["data/Items.json", "txt/story.txt"])
        for rel, record in restored.items():
            self.assertTrue(record["ok"])
        self.assertEqual(manifest_after["entries"], manifest_before["entries"])
        self.assertEqual(manifest_after["created"], manifest_before["created"])

        # .bak preservado apos o restore
        self.assertTrue((self.game_root / "txt" / "story.txt.bak").is_file())
        self.assertTrue((self.game_root / "data" / "Items.json.bak").is_file())

    def test_restore_validates_every_backup_before_the_first_game_write(self):
        tcli.main(
            [
                "apply",
                "--translated-dir",
                str(self.out_dir),
                "--game-root",
                str(self.game_root),
                "--i-approve-write-game-files",
            ]
        )
        translated_snapshot = snapshot(self.game_root)
        (self.game_root / "txt" / "story.txt.bak").write_bytes(b"tampered backup")

        code = tcli.main(["restore", "--manifest", str(self.manifest_path)])

        self.assertEqual(code, 2)
        self.assertEqual(snapshot(self.game_root), {
            **translated_snapshot,
            "txt/story.txt.bak": hashlib.sha256(b"tampered backup").hexdigest(),
        })

    def test_restore_uses_backup_bytes_sealed_before_the_first_game_write(self):
        tcli.main(
            [
                "apply",
                "--translated-dir",
                str(self.out_dir),
                "--game-root",
                str(self.game_root),
                "--i-approve-write-game-files",
            ]
        )
        story_backup = self.game_root / "txt" / "story.txt.bak"
        data_file = self.game_root / "data" / "Items.json"
        real_write_bytes = Path.write_bytes
        mutation_done = False

        def mutate_later_backup_then_write(path, data):
            nonlocal mutation_done
            if Path(path) == data_file and not mutation_done:
                mutation_done = True
                real_write_bytes(story_backup, b"changed after validation")
            return real_write_bytes(path, data)

        with mock.patch.object(Path, "write_bytes", new=mutate_later_backup_then_write):
            code = tcli.main(["restore", "--manifest", str(self.manifest_path)])

        self.assertEqual(code, 0)
        self.assertTrue(mutation_done)
        self.assertEqual(
            (self.game_root / "txt" / "story.txt").read_bytes(),
            self.story_original,
        )

    def test_approved_restore_uses_frozen_backups_after_confirmation(self):
        tcli.main(
            [
                "apply",
                "--translated-dir",
                str(self.out_dir),
                "--game-root",
                str(self.game_root),
                "--i-approve-write-game-files",
            ]
        )
        _snapshot_dir, approved_args = approved_restore_args(self.manifest_path)
        (self.game_root / "txt" / "story.txt.bak").write_bytes(
            b"changed after confirmation"
        )

        code = tcli.main(
            ["restore", "--manifest", str(self.manifest_path), *approved_args]
        )

        self.assertEqual(code, 0)
        self.assertEqual(
            (self.game_root / "txt" / "story.txt").read_bytes(),
            self.story_original,
        )

    def test_second_apply_is_idempotent_and_keeps_original_bak(self):
        """Cenario obrigatorio: .bak orfao + jogo intacto => reaplica.

        Fluxo: apply cria os .bak; restore devolve o jogo ao estado original
        (.bak permanecem como orfaos); novo apply com hash atual igual ao
        sha256_before registrado REAPLICA mantendo cada .bak byte-identico.
        """
        tcli.main(
            [
                "apply",
                "--translated-dir",
                str(self.out_dir),
                "--game-root",
                str(self.game_root),
                "--i-approve-write-game-files",
            ]
        )
        tcli.main(["restore", "--manifest", str(self.manifest_path)])
        bak_story = self.game_root / "txt" / "story.txt.bak"
        bak_items = self.game_root / "data" / "Items.json.bak"
        bak_story_bytes = bak_story.read_bytes()
        bak_items_bytes = bak_items.read_bytes()
        manifest_before = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        translated_story = (self.out_dir / "txt" / "story.txt").read_bytes()

        buffer = StringIO()
        with redirect_stdout(buffer):
            code = tcli.main(
                [
                    "apply",
                    "--translated-dir",
                    str(self.out_dir),
                    "--game-root",
                    str(self.game_root),
                    "--i-approve-write-game-files",
                ]
            )
        output = buffer.getvalue()

        self.assertEqual(code, 0)
        # Reaplicou: written > 0 e nota explicita de backup reaproveitado.
        self.assertIn("Aplicados: 2", output)
        self.assertIn("reaplicado", output)
        self.assertIn("backup original mantido", output)
        # Jogo continua com a versao traduzida aplicada.
        self.assertEqual(
            (self.game_root / "txt" / "story.txt").read_bytes(), translated_story
        )
        # .bak originais permanecem byte-identicos (nao regenerados).
        self.assertEqual(bak_story.read_bytes(), bak_story_bytes)
        self.assertEqual(bak_items.read_bytes(), bak_items_bytes)
        # Manifesto nao duplica entradas nem altera o registro original.
        manifest_after = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(len(manifest_after["entries"]), len(manifest_before["entries"]))
        self.assertEqual(manifest_after["entries"], manifest_before["entries"])

    def test_reapply_aborts_only_files_changed_since_backup(self):
        """Protecao: jogo modificado externamente => aborta com nota clara."""
        tcli.main(
            [
                "apply",
                "--translated-dir",
                str(self.out_dir),
                "--game-root",
                str(self.game_root),
                "--i-approve-write-game-files",
            ]
        )
        tcli.main(["restore", "--manifest", str(self.manifest_path)])
        story_path = self.game_root / "txt" / "story.txt"
        external_edit = self.story_original + b"EDIT EXTERNA\n"
        story_path.write_bytes(external_edit)

        buffer = StringIO()
        with redirect_stdout(buffer):
            code = tcli.main(
                [
                    "apply",
                    "--translated-dir",
                    str(self.out_dir),
                    "--game-root",
                    str(self.game_root),
                    "--i-approve-write-game-files",
                ]
            )
        output = buffer.getvalue()

        # Items.json segue no estado protegido => foi reaplicado;
        # story.txt mudou externamente => abortado sem escrita nele.
        self.assertEqual(code, 0)
        self.assertIn("Aplicados: 1", output)
        self.assertIn("abortado", output.lower())
        self.assertIn("jogo mudou desde o backup", output)
        self.assertIn("txt/story.txt", output)
        self.assertEqual(story_path.read_bytes(), external_edit)
        # .bak do arquivo protegido permanece intacto.
        bak_story = self.game_root / "txt" / "story.txt.bak"
        self.assertEqual(bak_story.read_bytes(), self.story_original)

    def test_reapply_over_own_output_does_not_need_restore(self):
        """Rodada seguinte sem restore: reaplica por cima do que gravamos.

        Apos um apply o jogo esta no hash que NOS gravamos
        (``sha256_after``). Reaplicar e legitimo e e o que permite refazer
        rodadas de traducao seguidas sem remover nenhum backup.
        """
        tcli.main(
            [
                "apply",
                "--translated-dir",
                str(self.out_dir),
                "--game-root",
                str(self.game_root),
                "--i-approve-write-game-files",
            ]
        )
        bak_before = {p: p.read_bytes() for p in self.game_root.rglob("*.bak")}
        translated_story = (self.out_dir / "txt" / "story.txt").read_bytes()
        translated_items = (self.out_dir / "data" / "Items.json").read_bytes()

        buffer = StringIO()
        with redirect_stdout(buffer):
            code = tcli.main(
                [
                    "apply",
                    "--translated-dir",
                    str(self.out_dir),
                    "--game-root",
                    str(self.game_root),
                    "--i-approve-write-game-files",
                ]
            )
        output = buffer.getvalue()

        self.assertEqual(code, 0)
        self.assertIn("Aplicados: 2", output)
        self.assertIn("backup original mantido", output)
        # Nenhum arquivo protegido: o estado atual e o nosso proprio.
        self.assertIn("protegidos (jogo mudou): 0", output)
        # Jogo mantem a versao traduzida.
        self.assertEqual(
            (self.game_root / "txt" / "story.txt").read_bytes(), translated_story
        )
        self.assertEqual(
            (self.game_root / "data" / "Items.json").read_bytes(), translated_items
        )
        # .bak intactos byte a byte.
        for path, data in bak_before.items():
            self.assertEqual(path.read_bytes(), data)
        # sha256_before preserva o estado original (restore continua valendo)
        # e sha256_after passa a ser o conteudo aplicado.
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        by_file = {e["file"]: e for e in manifest["entries"]}
        story = by_file["txt/story.txt"]
        self.assertEqual(
            story["sha256_before"], hashlib.sha256(self.story_original).hexdigest()
        )
        self.assertEqual(
            story["sha256_after"],
            hashlib.sha256((self.game_root / "txt" / "story.txt").read_bytes()).hexdigest(),
        )

    def test_external_edit_after_apply_aborts_even_with_sha256_after(self):
        """Aplicado e depois editado por fora: aborta, mesmo com sha256_after.

        Este e o caso que a autorizacao de re-aplicacao nao pode abrir:
        o estado atual nao e nem o original nem o que gravamos.
        """
        tcli.main(
            [
                "apply",
                "--translated-dir",
                str(self.out_dir),
                "--game-root",
                str(self.game_root),
                "--i-approve-write-game-files",
            ]
        )
        story_path = self.game_root / "txt" / "story.txt"
        external_edit = self.story_original + b"EDIT EXTERNA DEPOIS DO APPLY\n"
        story_path.write_bytes(external_edit)

        buffer = StringIO()
        with redirect_stdout(buffer):
            code = tcli.main(
                [
                    "apply",
                    "--translated-dir",
                    str(self.out_dir),
                    "--game-root",
                    str(self.game_root),
                    "--i-approve-write-game-files",
                ]
            )
        output = buffer.getvalue()

        # Items.json segue no estado nosso => reaplicado; story.txt foi
        # editado por fora => abortado sem escrita.
        self.assertEqual(code, 0)
        self.assertIn("Aplicados: 1", output)
        self.assertIn("protegidos (jogo mudou): 1", output)
        self.assertIn("jogo mudou desde o backup", output)
        self.assertEqual(story_path.read_bytes(), external_edit)
        bak_story = self.game_root / "txt" / "story.txt.bak"
        self.assertEqual(bak_story.read_bytes(), self.story_original)
        # O sha256_after do arquivo abortado continua registrado (o que
        # gravamos da ultima vez) mas NAO casa mais com o disco: e essa
        # divergencia que disparou a protecao, e ela permanece ate o arquivo
        # voltar a ser exatamente a nossa saida.
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        story = {e["file"]: e for e in manifest["entries"]}["txt/story.txt"]
        self.assertNotEqual(
            story["sha256_after"], hashlib.sha256(external_edit).hexdigest()
        )

    def test_exit_code_4_when_nothing_written_due_to_protection(self):
        """Exit 4: written == 0 e todos os arquivos abortados por protecao."""
        tcli.main(
            [
                "apply",
                "--translated-dir",
                str(self.out_dir),
                "--game-root",
                str(self.game_root),
                "--i-approve-write-game-files",
            ]
        )
        tcli.main(["restore", "--manifest", str(self.manifest_path)])
        # Modificacao externa em TODOS os arquivos protegidos.
        (self.game_root / "txt" / "story.txt").write_bytes(
            self.story_original + b"X"
        )
        (self.game_root / "data" / "Items.json").write_bytes(
            self.items_original + b" "
        )

        buffer = StringIO()
        with redirect_stdout(buffer):
            code = tcli.main(
                [
                    "apply",
                    "--translated-dir",
                    str(self.out_dir),
                    "--game-root",
                    str(self.game_root),
                    "--i-approve-write-game-files",
                ]
            )
        output = buffer.getvalue()

        self.assertEqual(code, 4)
        self.assertIn("Aplicados: 0", output)
        self.assertIn("protegidos (jogo mudou): 2", output)
        # Nada foi escrito: jogo continua nas versoes editadas externamente.
        self.assertEqual(
            (self.game_root / "txt" / "story.txt").read_bytes(),
            self.story_original + b"X",
        )
        self.assertEqual(
            (self.game_root / "data" / "Items.json").read_bytes(),
            self.items_original + b" ",
        )

    def test_orphan_bak_without_manifest_registers_bak_hash(self):
        """.bak orfao e manifesto perdido: hash do proprio .bak vira origem."""
        tcli.main(
            [
                "apply",
                "--translated-dir",
                str(self.out_dir),
                "--game-root",
                str(self.game_root),
                "--i-approve-write-game-files",
            ]
        )
        tcli.main(["restore", "--manifest", str(self.manifest_path)])
        self.manifest_path.unlink()  # manifesto perdido; .baks continuam

        buffer = StringIO()
        with redirect_stdout(buffer):
            code = tcli.main(
                [
                    "apply",
                    "--translated-dir",
                    str(self.out_dir),
                    "--game-root",
                    str(self.game_root),
                    "--i-approve-write-game-files",
                ]
            )
        output = buffer.getvalue()

        self.assertEqual(code, 0)
        self.assertIn("Aplicados: 2", output)
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        entries = {e["file"]: e for e in manifest["entries"]}
        self.assertEqual(sorted(entries), ["data/Items.json", "txt/story.txt"])
        for rel, entry in entries.items():
            original_pristine = {
                "txt/story.txt": self.story_original,
                "data/Items.json": self.items_original,
            }[rel]
            self.assertEqual(
                entry["sha256_before"],
                hashlib.sha256(original_pristine).hexdigest(),
            )
        # Jogo terminou traduzido e .baks preservados.
        self.assertEqual(
            (self.game_root / "txt" / "story.txt").read_bytes(),
            (self.out_dir / "txt" / "story.txt").read_bytes(),
        )
        self.assertTrue((self.game_root / "txt" / "story.txt.bak").is_file())


if __name__ == "__main__":
    unittest.main()
