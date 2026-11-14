#!/usr/bin/env python3
with open('d:/Dev/Desenvolvimento/Projetos/TradutorDGames/tests/test_nds_llm.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Replace from line 522 (index 521) to end
# Keep lines 1-521, replace the rest
new_tail = [
    '\n',
    'class ClassifyCombinedTests(unittest.TestCase):\n',
    '    def setUp(self):\n',
    '        self._tmp = tempfile.TemporaryDirectory()\n',
    '        self.dir = Path(self._tmp.name)\n',
    '    \n',
    '    def tearDown(self):\n',
    '        self._tmp.cleanup()\n',
    '    \n',
    '    def test_classify_br_more_with_charset_failure(self):\n',
    '        # Mais {BR} que o original E caractere fora do charset -> review\n',
    '        status, note = nds_llm.classify("あい", "A{BR}B{BR}C")\n',
    '        self.assertEqual(status, "review")\n',
    '        self.assertIn("quebras {BR} a mais", note)\n',
    '    \n',
    '\n',
    'class EnsureOutputDirAbsPathTests(unittest.TestCase):\n',
    '    def setUp(self):\n',
    '        self._tmp = tempfile.TemporaryDirectory()\n',
    '        self.dir = Path(self._tmp.name)\n',
    '    \n',
    '    def tearDown(self):\n',
    '        self._tmp.cleanup()\n',
    '    \n',
    '    def test__ensure_output_dir_absolute_translations_path(self):\n',
    '        # Caminho absoluto dentro de translations/ deve ser rejeitado\n',
    '        # independente de CWD\n',
    '        target = str(self.dir / "translations" / "nds_sunburst" / "ptbr.jsonl")\n',
    '        # Mock para que o caminho resolvido fique sob translations/\n',
    '        with mock.patch("pathlib.Path.cwd", return_value=self.dir):\n',
    '            with self.assertRaises(NdsError) as ctx:\n',
    '                nds_llm._ensure_output_dir(target)\n',
    '            self.assertIn("protegido", str(ctx.exception))\n',
    '    \n',
    '\n',
    'class BuildSystemPromptListGlossaryTests(unittest.TestCase):\n',
    '    def test_glossary_as_list_of_strings(self):\n',
    '        prompt = build_system_prompt(\n',
    '            glossary=["Digipendant = Digipendant", "Farm = Farm"]\n',
    '        )\n',
    '        self.assertIn("Glossary", prompt)\n',
    '        self.assertIn("Digipendant = Digipendant", prompt)\n',
    '        self.assertIn("Farm = Farm", prompt)\n',
    '    \n',
    '    def test_glossary_as_list_of_tuples(self):\n',
    '        prompt = build_system_prompt(glossary=[("Digipendant", "Digipendant")])\n',
    '        self.assertIn("Glossary", prompt)\n',
    '        self.assertIn("Digipendant = Digipendant", prompt)\n',
    '\n',
    'class EngineRetryNoRetryAfterTests(unittest.TestCase):\n',
    '    def setUp(self):\n',
    '        self._sleep = mock.patch.object(llm_engine.time, "sleep", lambda _s: None)\n',
    '        self._sleep.start()\n',
    '        self.addCleanup(self._sleep.stop)\n',
    '    \n',
    '    def test_retry_429_without_retry_after_uses_backoff(self):\n',
    '        # 429 sem header Retry-After: deve usar backoff padrao, nao o valor do header\n',
    '        scripted = _Scripted(_http_error(429), _completion(["1. Ola"]))\n',
    '        with mock.patch("urllib.request.urlopen", scripted):\n',
    '            result = _engine(retries=1).translate_batch(["こんにちは"])\n',
    '        self.assertEqual(result, ["Ola"])\n',
    '        # Deve ter tentado 2 vezes (original + 1 retry)\n',
    '        self.assertEqual(len(scripted.requests), 2)\n',
    '\n',
    'if __name__ == "__main__":  # pragma: no cover\n',
    '    unittest.main()\n',
]

# Keep lines 1-521 (index 0 to 521), then add new tail
# Line 521 is index 520, which is the blank line before class ClassifyCombinedTests
# Actually let me just replace from line 522 onwards
# The current line 522 is "class ClassifyCombinedTests(unittest.TestCase):"
# I need to replace from that line to the end

# Find the index of "if __name__ ==" line
start_marker = "if __name__ == \"__main__\":  # pragma: no cover"
start_idx = None
for i, line in enumerate(lines):
    if start_marker in line:
        start_idx = i
        break

if start_idx is None:
    print("Could not find start marker")
    exit(1)

# Replace from start_idx to end
new_lines = lines[:start_idx] + new_tail

with open('d:/Dev/Desenvolvimento/Projetos/TradutorDGames/tests/test_nds_llm.py', 'w', encoding='utf-8') as f:
    f.writelines(new_lines)

print(f'Rewritten {start_idx} onwards, total lines: {len(new_lines)}')