import pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g44.jsonl')
t = p.read_text(encoding='utf-8')
t2 = (t.replace('De verdade?', 'De verdade？')
        .replace('Pode fazer isso?', 'Pode fazer isso？')
        .replace('Ele te ouviu?', 'Ele te ouviu？')
        .replace('Não há um Tamer melhor…?', 'Não há um Tamer melhor…？')
        .replace('A Union é mesmo inútil?', 'A Union é mesmo inútil？')
        .replace('…Ah? Eles', '…Ah？ Eles'))
p.write_text(t2, encoding='utf-8')
print('corrigido interrogações')
