import json, pathlib

path = pathlib.Path('reports/nds_sunburst/unicos.jsonl')
for g in [49, 50, 51]:
    indices = set()
    for line in path.read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r['g'] == g:
            indices.add(r['i'])
    print(f"g{g}: {len(indices)} índices, min={min(indices)}, max={max(indices)}")
    print(f"  índices: {sorted(indices)}")