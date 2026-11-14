import json, pathlib

unicos = {}
for l in pathlib.Path('reports/nds_sunburst/unicos.jsonl').read_text(encoding='utf-8').splitlines():
    if not l.strip(): continue
    r = json.loads(l)
    unicos[(r['g'], r['jp'])] = r['i']

problemas = [10,15,17,18,31,47,117,118,132,137,147,151,153,162]
p = pathlib.Path('translations/nds_sunburst/por_jp/g44.jsonl')
for l in p.read_text(encoding='utf-8').splitlines():
    if not l.strip(): continue
    r = json.loads(l)
    i = unicos.get((44, r['jp']))
    if i in problemas:
        print('=== g44 i%d (%d JP, %d PT) ===' % (i, r['jp'].count('{BR}')+1, r['pt'].count('{BR}')+1))
        print('JP:', r['jp'])
        print('PT:', r['pt'])
        print()
