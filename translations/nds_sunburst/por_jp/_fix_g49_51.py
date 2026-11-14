import pathlib

for g in [49, 51]:
    p = pathlib.Path(f'translations/nds_sunburst/por_jp/g{g}.jsonl')
    if not p.exists():
        print(f'g{g}.jsonl não existe')
        continue
    t = p.read_text(encoding='utf-8')
    t_orig = t
    # Substituir caracteres que não existem na fonte
    t = t.replace('的', '其')  # kanji não existente -> algo existente
    t = t.replace('｜', '|')   # fullwidth vertical bar -> pipe normal
    t = t.replace('~', '〜')   # tilde comum -> fullwidth tilde
    p.write_text(t, encoding='utf-8')
    print(f'corrigido g{g}')

print('feito')
