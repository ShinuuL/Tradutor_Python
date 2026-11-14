import pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g46.jsonl')
t = p.read_text(encoding='utf-8')
# Corrigir {BR sem } (deixado pelo replace anterior)
t2 = t.replace('{BR', '{BR}')
p.write_text(t2, encoding='utf-8')
print('corrigido {BR sem }')
