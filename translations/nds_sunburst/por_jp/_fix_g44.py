import pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g44.jsonl')
t = p.read_text(encoding='utf-8')
n = t.count('，')
t2 = t.replace('，', ',')
p.write_text(t2, encoding='utf-8')
print('corrigido virgula chinesa:', n, '->', t2.count('，'))
