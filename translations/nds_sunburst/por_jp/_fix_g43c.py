import json, pathlib

unicos = {}
for l in pathlib.Path('reports/nds_sunburst/unicos.jsonl').read_text(encoding='utf-8').splitlines():
    if not l.strip(): continue
    r = json.loads(l)
    unicos[(r['g'], r['jp'])] = r['i']

p = pathlib.Path('translations/nds_sunburst/por_jp/g43.jsonl')
lotes = [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]

novos = {}
for r in lotes:
    i = unicos.get((43, r['jp']))
    if i in (22, 39, 46, 91):
        novos[i] = r

# i22: remover aspas duplas
r = novos[22]
r['pt'] = r['pt'].replace('"', '')

# i39: substituir virgula chinesa
r = novos[39]
r['pt'] = r['pt'].replace('，', ',')

# i46: substituir exclamação fullwidth
r = novos[46]
r['pt'] = r['pt'].replace('！', '!')

# i91: corrigir BR quebrado
r = novos[91]
r['pt'] = r['pt'].replace('E entãoBR}{', 'E então')

p.write_text(
    '\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n',
    encoding='utf-8',
)
print('corrigido', len(novos), 'entradas')
