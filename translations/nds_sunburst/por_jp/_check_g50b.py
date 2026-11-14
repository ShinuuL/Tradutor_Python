import json, pathlib
path = pathlib.Path('reports/nds_sunburst/unicos.jsonl')
for line in path.read_text(encoding='utf-8').splitlines():
    if not line.strip():
        continue
    r = json.loads(line)
    if r['g'] == 50 and r['i'] in [197,198,199]:
        print(f"i{r['i']}: {r['jp']}")
    if r['g'] == 51 and r['i'] in [121,128,129,130,131,132,133,134,135,136,137,138,139,140,141,142,143,144,145,146,147,148,149,150,151,152,153,154,155,157,158,160,161,162,164,165,166,167,168,169,170,171,172,173,174,175,176,177,178,179,180,181,182,183,184,185,186,187,188,189,190,191,192,193,194,195,196,197,198,199]:
        print(f"i{r['i']}: {r['jp']}")