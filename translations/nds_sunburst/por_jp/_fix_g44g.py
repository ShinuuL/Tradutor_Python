import pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g44.jsonl')
t = p.read_text(encoding='utf-8')
t2 = (t.replace('Hmm?', 'Hmm？')
        .replace('Eh?', 'Eh？')
        .replace('，', ','))
p.write_text(t2, encoding='utf-8')
print('corrigido ? e ，')
