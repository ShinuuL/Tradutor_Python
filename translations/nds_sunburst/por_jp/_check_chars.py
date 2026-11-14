import pathlib

for g in [49, 50, 51]:
    p = pathlib.Path(f'translations/nds_sunburst/por_jp/g{g}.jsonl')
    t = p.read_text(encoding='utf-8')
    special = set()
    for ch in t:
        if ord(ch) > 127:
            special.add(ch)
    print(f'g{g}: {len(special)} caracteres especiais')
    for c in sorted(special):
        print(f'  U+{ord(c):04X} {repr(ch)}')
