import json, pathlib

unicos = {}
for l in pathlib.Path('reports/nds_sunburst/unicos.jsonl').read_text(encoding='utf-8').splitlines():
    if not l.strip(): continue
    r = json.loads(l)
    unicos[(r['g'], r['jp'])] = r['i']

# Corrigir g43 i179
p43 = pathlib.Path('translations/nds_sunburst/por_jp/g43.jsonl')
lotes43 = [json.loads(l) for l in p43.read_text(encoding='utf-8').splitlines() if l.strip()]
for r in lotes43:
    if unicos.get((43, r['jp'])) == 179:
        BR = '{BR}'
        r['pt'] = ('Bem-vindo, {0xFFED}…'+BR+
                   'Estávamos esperando…'+BR+
                   'Por que um'+BR+
                   '{0xFFEE}Real Being{0xFFEE} como você'+BR+
                   'se opõe a nós, que somos'+BR+
                   'existências divinas'+BR+
                   'no {0xFFEE}Mundo Digital{0xFFEE}？'+BR+
                   'Ainda não entendo, mas…'+BR+
                   'Mas agora…')
        break
p43.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes43)+'\n', encoding='utf-8')
print('corrigido g43 i179')

# Corrigir g44
p44 = pathlib.Path('translations/nds_sunburst/por_jp/g44.jsonl')
lotes44 = [json.loads(l) for l in p44.read_text(encoding='utf-8').splitlines() if l.strip()]
BR = '{BR}'

for r in lotes44:
    i = unicos.get((44, r['jp']))
    if i == 15:
        r['pt'] = ('{0xFFED}.… Conte comigo。')
    elif i == 132:
        r['pt'] = ('O Pulsar e os outros'+BR+
                   'também estão se'+BR+
                   'esforçando。 Isso é só'+BR+
                   'o começo。')
    elif i == 147:
        r['pt'] = ('Esta luta de hoje…'+BR+
                   'Não posso perder。…'+BR+
                   'Como representante da'+BR+
                   'Union，'+BR+
                   'lutar contra eles…'+BR+
                   'Eu mesma…'+BR+
                   'Sou Sayó, a Tamer Platina da{0xFFEE}Night Crow{0xFFEE}。')
    elif i == 151:
        r['pt'] = ('VENCEDOR〜〜'+BR+
                   'O {0xFFED} da'+BR+
                   '{0xFFEE}Light Fang{0xFFEE}。…'+BR+
                   'O campeão da Union é'+BR+
                   'o {0xFFED} da'+BR+
                   '{0xFFEE}Light Fang{0xFFEE}。…'+BR+
                   'GREAT。… {0xFFED}。')

p44.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes44)+'\n', encoding='utf-8')
print('corrigido g44')
