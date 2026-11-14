import pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g49.jsonl')
t = p.read_text(encoding='utf-8')
# Substituir caracteres que não existem na fonte
t = t.replace('的', '其')  # kanji não existente
t = t.replace('|', '|')   # manter | como está
p.write_text(t, encoding='utf-8')
print('corrigido g49')
