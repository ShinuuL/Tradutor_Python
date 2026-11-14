import pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g46.jsonl')
t = p.read_text(encoding='utf-8')
t2 = t.replace('{br>', '{BR}').replace('<BR>', '{BR}').replace('<br>', '{BR}')
p.write_text(t2, encoding='utf-8')
print('corrigido {br> e <BR> e <br> para {BR}')
