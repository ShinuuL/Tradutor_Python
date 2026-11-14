import pathlib

for g in [49, 50, 51]:
    indices = set()
    for f in sorted(pathlib.Path('translations/nds_sunburst/por_jp').glob(f'_g{g}_*.tsv')):
        for l in f.read_text(encoding='utf-8').splitlines():
            if not l.strip() or '|' not in l:
                continue
            idx_str = l.split('|', 1)[0]
            idx_str = idx_str[1:]
            if ':' in idx_str:
                idx_str = idx_str.split(':')[0]
            try:
                i = int(idx_str)
                indices.add(i)
            except ValueError:
                pass
    print(f"g{g}: {len(indices)} índices em TSVs, min={min(indices)}, max={max(indices)}")
    print(f"  índice 0 presente: {0 in indices}")
    print(f"  índice 1 presente: {1 in indices}")