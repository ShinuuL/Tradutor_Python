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
    if i in (75,153,185,186):
        novos[i] = r

# i75: quebrar em 2 linhas (não fica linha vazia)
r = novos[75]
r['pt'] = ('Glare…'+BR+
           'Eles estão apenas sendo'+BR+
           'manipulados pelo {0xFFEE}Chrono Data{0xFFEE}。')

# i153: 6 tags {0xFFEE}
r = novos[153]
r['pt'] = ('Portanto, vamos excluir você。'+BR+
           'Controlar a'+BR+
           '{0xFFEE}MegaEvolução{0xFFEE} dos'+BR+
           'Digimon é…'+BR+
           'Nós somos…'+BR+
           'os {0xFFEE}Black Data{0xFFEE}。…'+BR+
           'Desapareçam。…'+BR+
           '{0xFFEE}Realização{0xFFEE}…')

# i185: 4 tags {0xFFEE}
r = novos[185]
r['pt'] = ('{0xFFEE}Vamos{0xFFEE}, receba isto…'+BR+
           'O {0xFFEE}Black Data Destruction{0xFFEE} de'+BR+
           '{0x010E}{0x010F} para o'+BR+
           '{0x0110}{0x0111}…')

# i186: 6 tags {0xFFEE}
r = novos[186]
r['pt'] = ('Hohoho… Como esperado, você'+BR+
           'também pode resistir…'+BR+
           'O {0xFFEE}Black{0xFFEE} Data'+BR+
           'Destruction{0xFFEE} apagará'+BR+
           'todos os'+BR+
           'dados no'+BR+
           '{0xFFEE}Mundo Digital{0xFFEE}…'+BR+
           'Com o próximo ataque, sua'+BR+
           'existência…')

p.write_text(
    '\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n',
    encoding='utf-8',
)
print('corrigido', len(novos), 'entradas')
