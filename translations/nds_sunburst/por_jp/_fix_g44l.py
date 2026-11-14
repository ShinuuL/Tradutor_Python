import json, pathlib

unicos = {}
for l in pathlib.Path('reports/nds_sunburst/unicos.jsonl').read_text(encoding='utf-8').splitlines():
    if not l.strip(): continue
    r = json.loads(l)
    unicos[(r['g'], r['jp'])] = r['i']

p = pathlib.Path('translations/nds_sunburst/por_jp/g44.jsonl')
lotes = [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]
BR = '{BR}'

for r in lotes:
    i = unicos.get((44, r['jp']))
    if i == 132:
        r['pt'] = ('O Pulsar e os outros'+BR+
                   'estão se esforçando。')
    elif i == 147:
        r['pt'] = ('Esta luta de hoje…'+BR+
                   'Não posso perder。…'+BR+
                   'Como representante'+BR+
                   'da Union，lutar'+BR+
                   'contra eles…'+BR+
                   'Eu mesma…'+BR+
                   'Sou Sayó, a Tamer'+BR+
                   'Platina da{0xFFEE}Night Crow{0xFFEE}。')
    elif i == 151:
        r['pt'] = ('VENCEDOR〜〜'+BR+
                   'O {0xFFED} da{BR}+
                   '{0xFFEE}Light Fang{0xFFEE}。…'+BR+
                   'O campeão da Union é'+BR+
                   'o {0xFFED} da'+BR+
                   '{0xFFEE}Light Fang{0xFFEE}。…'+BR+
                   'GREAT。… {0xFFED}。')

p.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes)+'\n', encoding='utf-8')
print('corrigido g44')
