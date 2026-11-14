import json, pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g46.jsonl')
lotes = [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]

for r in lotes:
    if r['i'] in (190, 197, 198, 199):
        print('=== g46 i%d ===' % r['i'])
        print('PT:', r['pt'])
        print()
