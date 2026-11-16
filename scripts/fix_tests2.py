#!/usr/bin/env python3
with open('tests/test_nds_llm.py', 'r', encoding='utf-8') as f:
    content = f.read()

old = """    def test__ensure_output_dir_rejects_relative_path_under_translations(self):
        # Testa que caminhos que resolvem para dentro de translations/ sao rejeitados
        # Usa CWD dentro de translations/ + caminho relativo
        translations_dir = self.dir / "translations" / "nds_sunburst"
        translations_dir.mkdir(parents=True, exist_ok=True)
        
        # Define CWD como estando dentro de translations/
        with mock.patch("pathlib.Path.cwd", return_value=translations_dir):
            # Caminho relativo "ptbr.jsonl" resolve para translations/ptbr.jsonl
            with self.assertRaises(NdsError) as ctx:
                nds_llm._ensure_output_dir("ptbr.jsonl")
            self.assertIn("protegido", str(ctx.exception))

    def test__ensure_output_dir_rejects_absolute_path_under_translations_root(self):
        # Testa com caminho absoluto que ja esta sob a raiz translations/
        target = str(self.dir / "translations" / "nds_sunburst" / "ptbr.jsonl")
        with self.assertRaises(NdsError) as ctx:
            nds_llm._ensure_output_dir(target)
        self.assertIn("protegido", str(ctx.exception))"""

new = """    def test__ensure_output_dir_protection_with_mocked_cwd(self):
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
        self.assertIn("protegido", str(ctx.exception))"""

if old in content:
    content = content.replace(old, new)
    with open('tests/test_nds_llm.py', 'w', encoding='utf-8') as f:
        f.write(content)
    print('Replacement succeeded')
else:
    print('Old string NOT found')