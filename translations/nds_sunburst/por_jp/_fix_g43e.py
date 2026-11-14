import pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g43.jsonl')
t = p.read_text(encoding='utf-8')
t2 = t.replace('\\"aquele\\"', 'aquele')
p.write_text(t2, encoding='utf-8')
print('corrigido:', t.count('\\"aquele\\"'), '->', t2.count('\\"aquele\\"'))
