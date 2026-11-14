import json, pathlib

unicos = {}
for l in pathlib.Path('reports/nds_sunburst/unicos.jsonl').read_text(encoding='utf-8').splitlines():
    if not l.strip(): continue
    r = json.loads(l)
    unicos[(r['g'], r['jp'])] = r['i']

problemas = [18,19,26,44,53,60,61,72,73,74,75,78,80,81,82,88,90,91,92,95,96,99,103,104,105,107,108,112,114,119,125,129,131,136,138,141,145,146,158,166,171,173,183,187,188,189,191,192,197,199]
p = pathlib.Path('translations/nds_sunburst/por_jp/g45.jsonl')
for l in p.read_text(encoding='utf-8').splitlines():
    if not l.strip(): continue
    r = json.loads(l)
    i = unicos.get((45, r['jp']))
    if i in problemas:
        print('=== g45 i%d (%d JP, %d PT) ===' % (i, r['jp'].count('{BR}')+1, r['pt'].count('{BR}')+1))
        print('JP:', r['jp'])
        print('PT:', r['pt'])
        print()
