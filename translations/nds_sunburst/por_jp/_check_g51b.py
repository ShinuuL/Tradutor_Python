import json, pathlib
path = pathlib.Path('reports/nds_sunburst/unicos.jsonl')
for line in path.read_text(encoding='utf-8').splitlines():
    if not line.strip():
        continue
    r = json.loads(line)
    if r['g'] == 51 and r['i'] in [5, 81, 82, 110]:
        print(f"i{r['i']}: {r['jp']}")