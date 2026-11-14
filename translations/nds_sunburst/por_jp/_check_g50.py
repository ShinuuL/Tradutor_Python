import json, pathlib
path = pathlib.Path('reports/nds_sunburst/unicos.jsonl')
for line in path.read_text(encoding='utf-8').splitlines():
    if not line.strip():
        continue
    r = json.loads(line)
    if r['g'] == 50 and r['i'] in [31,34,36,37,38,39,40,41,42,57,60,61,65,67,68,69,70,71,74,75,76,77,78,79,80,81,82,84,85,86,87,88,89,90,91,92,93,94,95,96,98]:
        print(f"i{r['i']}: {r['jp']}")