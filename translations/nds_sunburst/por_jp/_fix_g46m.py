import pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g46.jsonl')
t = p.read_text(encoding='utf-8')
n = t.count('{0xFFEE}Digi World{0xFFE')
t2 = t.replace('{0xFFEE}Digi World{0xFFE', '{0xFFEE}Digi World{0xFFEE}')
p.write_text(t2, encoding='utf-8')
print('corrigido:', n, 'ocorrências')
