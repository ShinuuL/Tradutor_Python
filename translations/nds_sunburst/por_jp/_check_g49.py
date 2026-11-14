import json, pathlib
path = pathlib.Path('reports/nds_sunburst/unicos.jsonl')
for line in path.read_text(encoding='utf-8').splitlines():
    if not line.strip():
        continue
    r = json.loads(line)
    if r['g'] == 49 and r['i'] in [32,33,34,35,36,37,38,39,40]:
        print(f"i{r['i']}: {r['jp']}")