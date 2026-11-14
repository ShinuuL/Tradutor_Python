import pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g49.jsonl')
t = p.read_text(encoding='utf-8')
t = t.replace('救', '救う')  # substituir kanji por palavra completa
t = t.replace('“', '「')  # aspas duplas para aspas japonesas
t = t.replace('”', '」')
t = t.replace('个', 'それ')  # kanji não existente
t = t.replace('是', '是是')  # kanji não existente
t = t.replace('这', 'これ')  # kanji não existente
p.write_text(t, encoding='utf-8')
print('corrigido g49')
