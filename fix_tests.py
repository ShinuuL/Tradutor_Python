#!/usr/bin/env python3
import re

with open('d:/Dev/Desenvolvimento/Projetos/TradutorDGames/tests/test_nds_llm.py', 'r', encoding='utf-8') as f:
    content = f.read()

old = """class ClassifyCombinedTests(unittest.TestCase):
    def test_classify_br_more_with_charset_failure(self):
        # Mais {BR} que o original E caractere fora do charset -> review
        status, note = nds_llm.classify("あい", "A{BR}B{BR}C")
        self.assertEqual(status, "review")
        self.assertIn("quebras {BR} a mais", note)

    def test__ensure_output_dir_absolute_translations_path(self):
        # Caminho absoluto dentro de translations/ deve ser rejeitado
        # independente de CWD
        target = str(self.dir / "translations" / "nds_sunburst" / "ptbr.jsonl")
        # Mock para que o caminho resolvido fique sob translations/
        with mock.patch("pathlib.Path.cwd", return_value=self.dir):
            with self.assertRaises(NdsError) as ctx:
                nds_llm._ensure_output_dir(target)
            self.assertIn("protegido", str(ctx.exception))

    class BuildSystemPromptListGlossaryTests(unittest.TestCase):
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
            self.addCleanup(self._sleep.stop())

        def test_retry_429_without_retry_after_uses_backoff(self):
            # 429 sem header Retry-After: deve usar backoff padrao, nao o valor do header
            scripted = _Scripted(_http_error(429), _completion(["1. Ola"]))
            with mock.patch("urllib.request.urlopen", scripted):
                result = _engine(retries=1).translate_batch(["こんにちは"])
            self.assertEqual(result, ["Ola"])
            # Deve ter tentado 2 vezes (original + 1 retry)
            self.assertEqual(len(scripted.requests), 2)

if __name__ == "__main__":  # pragma: no cover
    unittest.main()"""

new = """class ClassifyCombinedTests(unittest.TestCase):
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


class EnsureOutputDirAbsPathTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test__ensure_output_dir_absolute_translations_path(self):
        # Caminho absoluto dentro de translations/ deve ser rejeitado
        # independente de CWD
        target = str(self.dir / "translations" / "nds_sunburst" / "ptbr.jsonl")
        # Mock para que o caminho resolvido fique sob translations/
        with mock.patch("pathlib.Path.cwd", return_value=self.dir):
            with self.assertRaises(NdsError) as ctx:
                nds_llm._ensure_output_dir(target)
            self.assertIn("protegido", str(ctx.exception))


class BuildSystemPromptListGlossaryTests(unittest.TestCase):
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
        self.addCleanup(self._sleep.stop())

    def test_retry_429_without_retry_after_uses_backoff(self):
        # 429 sem header Retry-After: deve usar backoff padrao, nao o valor do header
        scripted = _Scripted(_http_error(429), _completion(["1. Ola"]))
        with mock.patch("urllib.request.urlopen", scripted):
            result = _engine(retries=1).translate_batch(["こんにちは"])
        self.assertEqual(result, ["Ola"])
        # Deve ter tentado 2 vezes (original + 1 retry)
        self.assertEqual(len(scripted.requests), 2)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()"""

if old in content:
    content = content.replace(old, new)
    with open('d:/Dev/Desenvolvimento/Projetos/TradutorDGames/tests/test_nds_llm.py', 'w', encoding='utf-8') as f:
        f.write(content)
    print('Substitution succeeded')
else:
    print('Old string not found')
    # Show what's around line 522
    lines = content.split('\n')
    for i in range(517, min(570, len(lines))):
        print(f'{i+1}: {lines[i]}')