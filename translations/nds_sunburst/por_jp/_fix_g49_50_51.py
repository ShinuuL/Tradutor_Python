import pathlib

for g in [49, 50, 51]:
    p = pathlib.Path(f'translations/nds_sunburst/por_jp/g{g}.jsonl')
    if not p.exists():
        print(f'g{g}.jsonl não existe')
        continue
    t = p.read_text(encoding='utf-8')
    t_orig = t
    t = t.replace('︳', '|')  # fullwidth broken bar -> pipe
    t = t.replace('的', '其')  # kanji não existente -> algo existente
    t = t.replace('～', '〜')  # tilde fullwidth -> meia largura
    p.write_text(t, encoding='utf-8')
    print(f'corrigido g{g}: {len(t)} chars (era {len(t_orig)})')

print('feito')
