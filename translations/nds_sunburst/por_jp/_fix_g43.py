import pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g43.jsonl')
t = p.read_text(encoding='utf-8')
n = t.count('<BR>')
t2 = t.replace('<BR>', '{BR}')
p.write_text(t2, encoding='utf-8')
print('corrigido <BR> -> {BR}:', n, 'ocorrências')
print('restantes:', t2.count('<BR>'))
