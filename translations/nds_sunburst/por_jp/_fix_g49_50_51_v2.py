import pathlib

for g in [49, 50, 51]:
    p = pathlib.Path(f'translations/nds_sunburst/por_jp/g{g}.jsonl')
    if not p.exists():
        continue
    t = p.read_text(encoding='utf-8')
    t_orig = t
    # Substituir caracteres problemáticos
    t = t.replace('|', '|')  # manter | como está, já está no PT
    t = t.replace('的', '其')  # kanji não existente
    t = t.replace('～', '〜')  # tilde fullwidth
    p.write_text(t, encoding='utf-8')
    print(f'corrigido g{g}')

print('feito')
