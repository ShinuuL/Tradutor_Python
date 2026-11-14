import pathlib

for g in [49, 51]:
    p = pathlib.Path(f'translations/nds_sunburst/por_jp/g{g}.jsonl')
    t = p.read_text(encoding='utf-8')
    # Substituir ︳ por |
    t = t.replace('︳', '|')
    # Substituir 的 por algo que existe na fonte (usar 其)
    t = t.replace('的', '其')
    p.write_text(t, encoding='utf-8')
    print(f'corrigido g{g}')

print('feito')
