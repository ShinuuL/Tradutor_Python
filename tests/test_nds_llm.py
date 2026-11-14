# -*- coding: utf-8 -*-
"""Testes da proposta de traducao via LLM remoto (escopo NDS).

Cobertura:
- ``classify``: SKIP vira ``skip`` com ``pt`` vazio; ``{BR}`` a menos e ok;
- retry em HTTP 429 (com ``Retry-After``) antes de desistir;
- 429 persistente falha o lote inteiro sem subdividir;
- ``finish_reason == "length"`` conta como falha do chunk, nao sucesso, e
  item isolado ganha uma nova tentativa com o teto dobrado;
- payload com ``max_tokens`` proporcional e ``Authorization: Bearer``;
- runner grava a proposta em ``reports/nds_sunburst/llm`` com cabecalho
  auditavel e NUNCA toca em ``translations/nds_sunburst/ptbr.jsonl``;
- charset derivado da fonte aceita ``…``/``？`` e recusa kanji sem glifo;
- ``build_system_prompt`` inclui glossario, SKIP e os placeholders do jogo.

Somente biblioteca padrao: o HTTP e falso, nenhuma chamada de rede real.
"""
import email.message
import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from tradutordgames import llm_engine
from tradutordgames.adapters import nds_llm
from tradutordgames.adapters.nds import NdsError
from tradutordgames.errors import TranslationError
from tradutordgames.llm_engine import OpenAICompatEngine
from tradutordgames.prompt import SKIP_MARKER, build_system_prompt


class _FakeResponse:
    def __init__(self, payload):
        if isinstance(payload, bytes):
            self._raw = payload
        else:
            self._raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class _Scripted:
    """urlopen falso: devolve os passos na ordem e guarda as requisicoes."""

    def __init__(self, *steps):
        self.steps = list(steps)
        self.requests = []

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return _FakeResponse(step)


def _completion(lines, finish_reason="stop", usage=None):
    return {
        "choices": [
            {
                "message": {"content": "\n".join(lines)},
                "finish_reason": finish_reason,
            }
        ],
        "usage": usage
        if usage is not None
        else {
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "total_tokens": 15,
            "cost": 0.001,
        },
    }


def _http_error(code, retry_after=None):
    headers = email.message.Message()
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return urllib.error.HTTPError(
        "http://fake/v1/chat/completions",
        code,
        "erro",
        headers,
        io.BytesIO(b'{"error": {"message": "cota estourada"}}'),
    )


def _engine(**kwargs):
    options = {
        "base_url": "http://fake/v1",
        "model": "fake/model",
        "chunk_size": 5,
        "retries": 2,
    }
    options.update(kwargs)
    return OpenAICompatEngine(**options)


def _write_jsonl(path, rows):
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )
    return path


def _records(path):
    """Linhas do lote sem o cabecalho (primeira linha)."""
    rows = [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line
    ]
    return rows[1:]


def _header(path):
    return json.loads(Path(path).read_text(encoding="utf-8").splitlines()[0])


class ClassifyTests(unittest.TestCase):
    def test_skip_marks_line_as_skip(self):
        status, note = nds_llm.classify("ABC", SKIP_MARKER)
        self.assertEqual(status, "skip")
        self.assertIn("SKIP", note)

    def test_plain_translation_is_ok(self):
        self.assertEqual(nds_llm.classify("こんにちは", "Ola"), ("ok", ""))

    def test_empty_answer_needs_review(self):
        status, note = nds_llm.classify("こんにちは", "  ")
        self.assertEqual(status, "review")
        self.assertIn("sem resposta", note)

    def test_charset_rejects_kanji_without_glyph(self):
        status, note = nds_llm.classify("こんにちは", "Ola 世界")
        self.assertEqual(status, "review")
        self.assertIn("fora do charset", note)

    def test_charset_follows_the_font(self):
        # ``…`` e ``？`` existem em GLYPHS: a traducao pode usa-los.
        self.assertEqual(nds_llm.classify("こんにちは", "Espera…"), ("ok", ""))
        self.assertEqual(nds_llm.classify("こんにちは", "Tudo bem？"), ("ok", ""))

    def test_tags_do_not_count_as_stray_chars(self):
        self.assertEqual(
            nds_llm.classify("あ{0xFFED}い", "Oi {0xFFED}, tudo bem"),
            ("ok", ""),
        )

    def test_accents_are_accepted(self):
        self.assertEqual(nds_llm.classify("こんにちは", "coração, você!"), ("ok", ""))

    def test_fewer_br_tags_is_ok(self):
        # Mesma regra do check oficial: menos linhas que o original e valido
        # (pt-BR costuma encurtar), mais linhas nao.
        self.assertEqual(nds_llm.classify("あ{BR}い", "A B"), ("ok", ""))

    def test_extra_br_tags_needs_review(self):
        status, note = nds_llm.classify("あい", "A{BR}B")
        self.assertEqual(status, "review")
        self.assertIn("{BR}", note)


class EngineRemoteTests(unittest.TestCase):
    def setUp(self):
        self._sleep = mock.patch.object(llm_engine.time, "sleep", lambda _s: None)
        self._sleep.start()
        self.addCleanup(self._sleep.stop)

    def test_retry_on_429_uses_retry_after(self):
        scripted = _Scripted(_http_error(429, retry_after=0), _completion(["1. Ola"]))
        with mock.patch("urllib.request.urlopen", scripted):
            result = _engine(retries=1).translate_batch(["こんにちは"])
        self.assertEqual(result, ["Ola"])
        self.assertEqual(len(scripted.requests), 2)

    def test_503_is_retried(self):
        scripted = _Scripted(_http_error(503), _completion(["1. Ola"]))
        with mock.patch("urllib.request.urlopen", scripted):
            result = _engine(retries=1).translate_batch(["こんにちは"])
        self.assertEqual(result, ["Ola"])

    def test_400_is_not_retried(self):
        scripted = _Scripted(_http_error(400))
        with mock.patch("urllib.request.urlopen", scripted):
            with self.assertRaises(TranslationError):
                _engine(retries=3).translate_batch(["こんにちは"])
        self.assertEqual(len(scripted.requests), 1)

    def test_truncated_answer_is_a_chunk_failure(self):
        scripted = _Scripted(
            _completion(["1. Ola"], finish_reason="length"),
            _completion(["1. Ola"], finish_reason="length"),
        )
        with mock.patch("urllib.request.urlopen", scripted):
            with self.assertRaises(TranslationError) as ctx:
                _engine(chunk_size=1, retries=0).translate_batch(["こんにちは"])
        self.assertIn("truncada", str(ctx.exception))
        # Mensagem cita o teto REALMENTE enviado na ultima tentativa (dobrado).
        self.assertIn("520", str(ctx.exception))

    def test_truncated_singleton_retries_with_double_cap(self):
        scripted = _Scripted(
            _completion(["1. Ola"], finish_reason="length"),
            _completion(["1. Ola"]),
        )
        with mock.patch("urllib.request.urlopen", scripted):
            result = _engine(chunk_size=1, retries=0).translate_batch(["こんにちは"])
        self.assertEqual(result, ["Ola"])
        sent = [json.loads(request.data.decode("utf-8")) for request in scripted.requests]
        self.assertEqual(sent[0]["max_tokens"], 260)
        self.assertEqual(sent[1]["max_tokens"], 520)

    def test_truncated_chunk_is_subdivided(self):
        scripted = _Scripted(
            _completion(["1. A"], finish_reason="length"),
            _completion(["1. A"]),
            _completion(["1. B"]),
        )
        with mock.patch("urllib.request.urlopen", scripted):
            translations, failed = _engine(chunk_size=2, retries=0).translate_batch_resilient(
                ["あ", "い"]
            )
        self.assertEqual(translations, ["A", "B"])
        self.assertEqual(failed, [])

    def test_truncated_item_reports_truncation_note(self):
        scripted = _Scripted(*[_completion(["1. Ola"], finish_reason="length")] * 2)
        reasons = {}
        with mock.patch("urllib.request.urlopen", scripted):
            translations, failed = _engine(
                chunk_size=1, retries=0
            ).translate_batch_resilient(["あ"], collect_reasons=reasons)
        self.assertEqual(translations, [""])
        self.assertEqual(failed, [0])
        self.assertEqual(reasons[0], llm_engine.NOTE_TRUNCATED)

    def test_persistent_429_fails_batch_without_subdividing(self):
        # 5 itens + chunk_size 5: subdividir viraria ~27 chamadas contra a
        # mesma cota. O lote inteiro falha com retries+1 requisicoes.
        scripted = _Scripted(*[_http_error(429, retry_after=0)] * 3)
        engine = _engine(chunk_size=5, retries=2)
        reasons = {}
        with mock.patch("urllib.request.urlopen", scripted):
            translations, failed = engine.translate_batch_resilient(
                ["あ", "い", "う", "え", "お"], collect_reasons=reasons
            )
        self.assertEqual(len(scripted.requests), 3)
        self.assertEqual(translations, [""] * 5)
        self.assertEqual(failed, [0, 1, 2, 3, 4])
        self.assertEqual(
            set(reasons.values()), {llm_engine.NOTE_UNAVAILABLE}
        )

    def test_translate_batch_raises_rate_limit_error(self):
        scripted = _Scripted(*[_http_error(429, retry_after=0)] * 2)
        with mock.patch("urllib.request.urlopen", scripted):
            with self.assertRaises(llm_engine.TranslationRateLimitError):
                _engine(retries=1).translate_batch(["あ"])

    def test_retry_after_above_cap_is_clipped(self):
        delays = []
        scripted = _Scripted(_http_error(429, retry_after=120), _completion(["1. Ola"]))
        with mock.patch.object(llm_engine.time, "sleep", delays.append):
            with mock.patch("urllib.request.urlopen", scripted):
                _engine(retries=1).translate_batch(["あ"])
        self.assertTrue(delays)
        self.assertLessEqual(max(delays), llm_engine._MAX_RETRY_AFTER_SECONDS)

    def test_payload_sends_bearer_headers_and_max_tokens(self):
        scripted = _Scripted(_completion(["1. A", "2. B"]))
        engine = _engine(
            chunk_size=2,
            api_key="sk-teste",
            extra_headers={"HTTP-Referer": "https://exemplo", "X-Title": "TDG"},
        )
        with mock.patch("urllib.request.urlopen", scripted):
            engine.translate_batch(["あ", "い"])
        request = scripted.requests[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer sk-teste")
        self.assertEqual(request.get_header("Http-referer"), "https://exemplo")
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["max_tokens"], 2 * 260)
        self.assertAlmostEqual(payload["temperature"], 0.2)

    def test_usage_is_accumulated(self):
        scripted = _Scripted(_completion(["1. A"]))
        engine = _engine(chunk_size=1)
        with mock.patch("urllib.request.urlopen", scripted):
            engine.translate_batch(["あ"])
        usage = engine.take_usage()
        self.assertEqual(usage["total_tokens"], 15)
        self.assertAlmostEqual(usage["cost"], 0.001)
        self.assertEqual(engine.take_usage()["total_tokens"], 0)

    def test_local_engine_stays_without_authorization(self):
        scripted = _Scripted(_completion(["1. A"]))
        with mock.patch("urllib.request.urlopen", scripted):
            _engine(chunk_size=1).translate_batch(["あ"])
        self.assertIsNone(scripted.requests[0].get_header("Authorization"))


class PromptTests(unittest.TestCase):
    def test_prompt_keeps_placeholders_and_skip(self):
        prompt = build_system_prompt()
        for token in ("{BR}", "{0xXXXX}", "%s", "%d", "pt-BR", SKIP_MARKER):
            self.assertIn(token, prompt)
        self.assertIn("one per line", prompt)

    def test_prompt_embeds_glossary(self):
        prompt = build_system_prompt(glossary={"Digipendant": "Digipendant"})
        self.assertIn("Glossary", prompt)
        self.assertIn("Digipendant = Digipendant", prompt)

    def test_prompt_can_disable_skip(self):
        self.assertNotIn(SKIP_MARKER, build_system_prompt(allow_skip=False))


class PendingTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_only_todo_rows_are_read(self):
        path = _write_jsonl(
            self.dir / "export.jsonl",
            [
                {"group": 1, "index": 0, "jp": "あ", "pt": "", "status": "todo"},
                {"group": 1, "index": 1, "jp": "い", "pt": "B", "status": "ok"},
                {"group": 1, "index": 2, "jp": "う", "pt": "", "status": "todo"},
                {"group": 1, "index": 2, "jp": "う", "pt": "", "status": "todo"},
                {"group": "x", "index": 3, "jp": "え", "status": "todo"},
            ],
        )
        self.assertEqual(
            nds_llm.load_pending(str(path)),
            [
                {"group": 1, "index": 0, "jp": "あ"},
                {"group": 1, "index": 2, "jp": "う"},
            ],
        )

    def test_missing_file_raises(self):
        with self.assertRaises(NdsError):
            nds_llm.load_pending(str(self.dir / "nada.jsonl"))

    def test_glossary_parsing(self):
        path = self.dir / "glossario.txt"
        path.write_text(
            "# comentario\nDigipendant = Digipendant\nFarm = Farm\nlixo\n",
            encoding="utf-8",
        )
        self.assertEqual(
            nds_llm.load_glossary(str(path)),
            {"Digipendant": "Digipendant", "Farm": "Farm"},
        )


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self._sleep = mock.patch.object(llm_engine.time, "sleep", lambda _s: None)
        self._sleep.start()
        self.addCleanup(self._sleep.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def _rows(self):
        return [
            {"group": 1, "index": 0, "jp": "こんにちは"},
            {"group": 1, "index": 1, "jp": "ABC"},
            {"group": 1, "index": 2, "jp": "ありがとう"},
        ]

    def test_writes_proposal_per_batch(self):
        engine = _engine(chunk_size=5)
        scripted = _Scripted(_completion(["1. Ola", "2. SKIP", "3. Obrigado"]))
        out_dir = self.dir / "reports" / "llm"
        with mock.patch("urllib.request.urlopen", scripted):
            summary = nds_llm.translate_pending(
                self._rows(), engine, out_dir=out_dir
            )
        self.assertEqual(summary["lotes"], 1)
        self.assertEqual(summary["ok"], 2)
        self.assertEqual(summary["skip"], 1)
        self.assertEqual(summary["review"], 0)
        dest = Path(summary["arquivos"][0])
        self.assertEqual(dest.name, "lote_0001.jsonl")
        records = _records(dest)
        self.assertEqual([record["status"] for record in records], ["ok", "skip", "ok"])
        self.assertEqual(records[0]["pt"], "Ola")
        self.assertEqual(records[0]["jp"], "こんにちは")
        self.assertEqual(records[1]["pt"], "")
        self.assertIn("usage", records[0])
        self.assertEqual(records[0]["usage"]["total_tokens"], 15)
        self.assertEqual(summary["usage"]["total_tokens"], 15)

        header = _header(dest)
        self.assertEqual(header["tipo"], "cabecalho")
        self.assertEqual(header["lote"], 1)
        self.assertEqual(header["model"], engine.model)
        self.assertEqual(header["base_url"], engine.base_url)
        self.assertTrue(header["gerado_em"])

    def test_existing_batch_is_not_overwritten(self):
        engine = _engine(chunk_size=5)
        out_dir = self.dir / "llm"
        out_dir.mkdir()
        existing = out_dir / "lote_0001.jsonl"
        existing.write_text('{"revisado": true}\n', encoding="utf-8")
        scripted = _Scripted(_completion(["1. Ola"]))
        with mock.patch("urllib.request.urlopen", scripted):
            with self.assertRaises(NdsError):
                nds_llm.translate_pending(
                    [{"group": 1, "index": 0, "jp": "こんにちは"}],
                    engine,
                    out_dir=out_dir,
                )
        self.assertEqual(existing.read_text(encoding="utf-8"), '{"revisado": true}\n')

    def test_protection_is_anchored_on_project_root(self):
        root = nds_llm.PROTECTED_ROOT.parent
        self.assertTrue((root / "pyproject.toml").exists())
        with mock.patch("pathlib.Path.cwd", return_value=self.dir):
            with self.assertRaises(NdsError):
                nds_llm._ensure_output_dir(nds_llm.PROTECTED_ROOT)

    def test_invalid_charset_goes_to_review(self):
        engine = _engine(chunk_size=5)
        scripted = _Scripted(_completion(["1. Ola 世界"]))
        out_dir = self.dir / "llm"
        with mock.patch("urllib.request.urlopen", scripted):
            summary = nds_llm.translate_pending(
                [{"group": 2, "index": 0, "jp": "こんにちは"}],
                engine,
                out_dir=out_dir,
            )
        record = _records(summary["arquivos"][0])[0]
        self.assertEqual(record["status"], "review")
        self.assertIn("fora do charset", record["note"])

    def test_failed_item_does_not_break_the_batch(self):
        class _FailingEngine:
            def translate_batch_resilient(self, texts, collect_reasons=None):
                if collect_reasons is not None:
                    collect_reasons[1] = "motor de traducao indisponivel"
                return ["Ola", "", "Obrigado"], [1]

        summary = nds_llm.translate_pending(
            self._rows(), _FailingEngine(), out_dir=self.dir / "llm"
        )
        records = _records(summary["arquivos"][0])
        self.assertEqual([record["status"] for record in records], ["ok", "review", "ok"])
        self.assertEqual(records[1]["note"], "motor de traducao indisponivel")
        self.assertEqual(summary["review"], 1)

    def test_never_writes_the_official_map(self):
        translations = self.dir / "translations" / "nds_sunburst"
        translations.mkdir(parents=True)
        official = translations / "ptbr.jsonl"
        _write_jsonl(
            official,
            [{"group": 1, "index": 0, "jp": "こんにちは", "pt": "Ola", "status": "ok"}],
        )
        before = official.read_bytes()

        engine = _engine(chunk_size=5)
        scripted = _Scripted(_completion(["1. Ola"]))
        with mock.patch("urllib.request.urlopen", scripted):
            nds_llm.translate_pending(
                [{"group": 1, "index": 0, "jp": "こんにちは"}],
                engine,
                out_dir=self.dir / "llm",
            )
        self.assertEqual(official.read_bytes(), before)

        with mock.patch.object(nds_llm, "PROTECTED_ROOT", translations):
            with mock.patch("urllib.request.urlopen", scripted):
                with self.assertRaises(NdsError):
                    nds_llm.translate_pending(
                        [{"group": 1, "index": 0, "jp": "こんにちは"}],
                        engine,
                        out_dir=translations,
                    )
        self.assertEqual(official.read_bytes(), before)


class BuildEngineTests(unittest.TestCase):
    def test_requires_api_key(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(NdsError):
                nds_llm.build_engine()

    def test_openrouter_headers_and_prompt(self):
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "sk-teste"}):
            engine = nds_llm.build_engine(glossary={"Farm": "Farm"})
        self.assertEqual(engine.api_key, "sk-teste")
        self.assertEqual(engine.base_url, nds_llm.DEFAULT_BASE_URL)
        self.assertEqual(engine.extra_headers["X-Title"], "TradutorDGames")
        self.assertIn("Farm = Farm", engine.system_prompt)
        self.assertEqual(engine.temperature, nds_llm.DEFAULT_TEMPERATURE)


class ClassifyCombinedTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_classify_br_more_with_charset_failure(self):
        # Mais {BR} que o original E caractere fora do charset -> review
        status, note = nds_llm.classify("あい", "A{BR}B{BR}C")
        self.assertEqual(status, "review")
        self.assertIn("quebras {BR} a mais", note)

    def test__ensure_output_dir_protection_with_mocked_cwd(self):
        # Testa protecao com CWD mockado, similar ao teste existente
        with mock.patch("pathlib.Path.cwd", return_value=self.dir):
            with self.assertRaises(NdsError) as ctx:
                nds_llm._ensure_output_dir(nds_llm.PROTECTED_ROOT)
            self.assertIn("protegido", str(ctx.exception))

    def test__ensure_output_dir_absolute_path_within_translations(self):
        # Testa que caminho absoluto dentro de translations/ e rejeitado
        # usando o caminho absoluto real da raiz do projeto
        target = str(nds_llm.PROTECTED_ROOT)
        with self.assertRaises(NdsError) as ctx:
            nds_llm._ensure_output_dir(target)
        self.assertIn("protegido", str(ctx.exception))
        def test_glossary_as_list_of_strings(self):
            prompt = build_system_prompt(
                glossary=["Digipendant = Digipendant", "Farm = Farm"]
            )
            self.assertIn("Glossary", prompt)
            self.assertIn("Digipendant = Digipendant", prompt)
            self.assertIn("Farm = Farm", prompt)

        def test_glossary_as_list_of_tuples(self):
            prompt = build_system_prompt(glossary=[("Digipendant", "Digipendant")])
            self.assertIn("Glossary", prompt)
            self.assertIn("Digipendant = Digipendant", prompt)

    class EngineRetryNoRetryAfterTests(unittest.TestCase):
        def setUp(self):
            self._sleep = mock.patch.object(llm_engine.time, "sleep", lambda _s: None)
            self._sleep.start()
            self.addCleanup(self._sleep.stop)

        def test_retry_429_without_retry_after_uses_backoff(self):
            # 429 sem header Retry-After: deve usar backoff padrao, nao o valor do header
            scripted = _Scripted(_http_error(429), _completion(["1. Ola"]))
            with mock.patch("urllib.request.urlopen", scripted):
                result = _engine(retries=1).translate_batch(["こんにちは"])
            self.assertEqual(result, ["Ola"])
            # Deve ter tentado 2 vezes (original + 1 retry)
            self.assertEqual(len(scripted.requests), 2)
