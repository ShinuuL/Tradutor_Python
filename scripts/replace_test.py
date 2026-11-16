#!/usr/bin/env python3
import re

with open('tests/test_nds_llm.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Read the file and find the method to replace
# We'll replace the test__ensure_output_dir_absolute_translations_path method
# with two new tests

# Find the method using a broad pattern
start_marker = '    def test__ensure_output_dir_absolute_translations_path(self):'
end_marker = '    class BuildSystemPromptListGlossaryTests'

start_idx = content.find(start_marker)
if start_idx < 0:
    print('Start marker not found')
    exit(1)

end_idx = content.find(end_marker)
if end_idx < 0:
    print('End marker not found')
    exit(1)

# Extract the old method content
old_method = content[start_idx:end_idx]

# New methods
new_methods = '''    def test__ensure_output_dir_rejects_relative_path_under_translations(self):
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
        self.assertIn("protegido", str(ctx.exception))'''

# Replace
new_content = content.replace(old_method, new_methods)

with open('tests/test_nds_llm.py', 'w', encoding='utf-8') as f:
    f.write(new_content)

print('Replacement done')