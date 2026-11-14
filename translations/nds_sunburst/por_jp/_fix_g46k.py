import json, pathlib

unicos = {}
for l in pathlib.Path('reports/nds_sunburst/unicos.jsonl').read_text(encoding='utf-8').splitlines():
    if not l.strip(): continue
    r = json.loads(l)
    unicos[(r['g'], r['jp'])] = r['i']

p = pathlib.Path('translations/nds_sunburst/por_jp/g46.jsonl')
lotes = [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]

for r in lotes:
    i = unicos.get((46, r['jp']))
    if i == 190:
        print('ANTES:', r['pt'][-80:])
        r['pt'] = r['pt'].replace('{0xFFE', '{0xFFEE}')
        print('DEPOIS:', r['pt'][-80:])

p.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n', encoding='utf-8')
print('feito')
