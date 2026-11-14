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
    if i in (72, 87, 89, 91):
        novos[i] = r

# i72: remover «»
r = novos[72]
r['pt'] = r['pt'].replace('«', '').replace('»', '')

# i87: remover aspas duplas
r = novos[87]
r['pt'] = r['pt'].replace('"', '')

# i89: remover ♪
r = novos[89]
r['pt'] = r['pt'].replace('♪', '')

# i91: remover { solto no final
r = novos[91]
r['pt'] = r['pt'].replace('E então{', 'E então')

p.write_text(
    '\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n',
    encoding='utf-8',
)
print('corrigido', len(novos), 'entradas')
