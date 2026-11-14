import pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g46.jsonl')
t = p.read_text(encoding='utf-8')
t2 = t.replace('{BR>', '{BR}').replace('~', '').replace('～', '')
p.write_text(t2, encoding='utf-8')
print('corrigido {BR>, ~ e ～')
