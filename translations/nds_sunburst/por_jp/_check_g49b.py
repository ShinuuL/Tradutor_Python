import json, pathlib
path = pathlib.Path('reports/nds_sunburst/unicos.jsonl')
for line in path.read_text(encoding='utf-8').splitlines():
    if not line.strip():
        continue
    r = json.loads(line)
    if r['g'] == 49 and r['i'] in [59,60,62,63,64,65,66,67,68,69,70,72,73,74,75,76,77,78,79,80,88,119]:
        print(f"i{r['i']}: {r['jp']}")