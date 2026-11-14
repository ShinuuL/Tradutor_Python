import pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g49.jsonl')
t = p.read_text(encoding='utf-8')
t = t.replace('救う', 'salvar')
p.write_text(t, encoding='utf-8')
print('corrigido g49')
