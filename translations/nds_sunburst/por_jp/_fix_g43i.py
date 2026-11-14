import json, pathlib

unicos = {}
for l in pathlib.Path('reports/nds_sunburst/unicos.jsonl').read_text(encoding='utf-8').splitlines():
    if not l.strip(): continue
    r = json.loads(l)
    unicos[(r['g'], r['jp'])] = r['i']

p = pathlib.Path('translations/nds_sunburst/por_jp/g43.jsonl')
lotes = [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]

BR = '{BR}'

novos = {}
for r in lotes:
    i = unicos.get((43, r['jp']))
    if i == 186:
        novos[i] = r

r = novos[186]
r['pt'] = ('Hohoho… Como esperado, você'+BR+
           '{0xFFEE}pode{0xFFEE} resistir…'+BR+
           'O {0xFFEE}Black Data Destruction{0xFFEE} apagará'+BR+
           'todos os'+BR+
           'dados no'+BR+
           '{0xFFEE}Mundo Digital{0xFFEE}…'+BR+
           'Com o próximo ataque, sua'+BR+
           'existência…')

p.write_text(
    '\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n',
    encoding='utf-8',
)
print('corrigido i186')
