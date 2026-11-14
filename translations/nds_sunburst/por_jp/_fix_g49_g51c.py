import pathlib

for g in [49, 51]:
    p = pathlib.Path(f'translations/nds_sunburst/por_jp/g{g}.jsonl')
    t = p.read_text(encoding='utf-8')
    # Substituir ｜ por nada (remover)
    t = t.replace('｜', '')
    t = t.replace('~', '〜')  # tilde comum -> fullwidth tilde
    t = t.replace('的', '其')  # kanji não existente
    p.write_text(t, encoding='utf-8')
    print(f'corrigido g{g}')

print('feito')
