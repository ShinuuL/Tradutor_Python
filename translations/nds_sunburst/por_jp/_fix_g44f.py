import pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g44.jsonl')
t = p.read_text(encoding='utf-8')
t2 = t.replace('"{0xFFEE}Transfield{0xFFEE}"', '{0xFFEE}Transfield{0xFFEE}')
t2 = t2.replace('Pode fazer isso?', 'Pode fazer isso？')
t2 = t2.replace('Ele te ouviu?', 'Ele te ouviu？')
t2 = t2.replace('Não há um Tamer melhor…?', 'Não há um Tamer melhor…？')
t2 = t2.replace('A Union é mesmo inútil?', 'A Union é mesmo inútil？')
t2 = t2.replace('…Ah? Eles', '…Ah？ Eles')
p.write_text(t2, encoding='utf-8')
print('corrigido aspas e interrogações')
