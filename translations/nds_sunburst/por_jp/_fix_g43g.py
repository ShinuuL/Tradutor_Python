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
    if i in (75,91,153,179,185,186):
        novos[i] = r

# i75: remover linha vazia, mesclar em 2 linhas
r = novos[75]
r['pt'] = ('Glare…'+BR+
           'Eles estão apenas sendo manipulados pelo {0xFFEE}Chrono Data{0xFFEE}。')

# i91: tags na ordem exata (7 tags)
r = novos[91]
r['pt'] = ('Então, Darkdramon… vocês ficam com'+BR+
           'o programa de bloqueio da'+BR+
           '{0xFFEE}Center Bridge{0xFFEE}. Sayó, você'+BR+
           'se houver alguma nova'+BR+
           'atividade dos'+BR+
           '{0xFFEE}Night Crow{0xFFEE}, entre em'+BR+
           'contato imediatamente, {0xFFED}. Você'+BR+
           'vigia a'+BR+
           '{0xFFEE}Center Bridge{0xFFEE}。')

# i153: adicionar 2 tags {0xFFEE} (total 6)
r = novos[153]
r['pt'] = ('Portanto, vamos excluir você。'+BR+
           'Controlar a'+BR+
           'MegaEvolução dos'+BR+
           'Digimon é…'+BR+
           'Nós somos…'+BR+
           'os {0xFFEE}Black Data{0xFFEE}。…'+BR+
           'Desapareçam。…'+BR+
           '{0xFFEE}Realização{0xFFEE}…')

# i179: adicionar 4 tags {0xFFEE} (total 9 tags: 1 FFED + 8 FFEE)
r = novos[179]
r['pt'] = ('Bem-vindo, {0xFFED}…'+BR+
           'Estávamos esperando…'+BR+
           'Por que um'+BR+
           '{0xFFEE}Real Being{0xFFEE} como você'+BR+
           'se opõe a nós, que somos'+BR>
           'existências divinas'+BR>
           'no {0xFFEE}Mundo Digital{0xFFEE}？'+BR+
           'Ainda não entendo, mas…'+BR+
           'Mas agora…')

# i185: adicionar 2 tags {0xFFEE} (total 4)
r = novos[185]
r['pt'] = ('Vamos, receba isto…'+BR+
           'O {0xFFEE}Black Data Destruction{0xFFEE} de'+BR+
           '{0x010E}{0x010F} para o'+BR+
           '{0x0110}{0x0111}…')

# i186: adicionar 2 tags {0xFFEE} (total 6)
r = novos[186]
r['pt'] = ('Hohoho… Como esperado, você'+BR+
           'também pode resistir…'+BR+
           'O {0xFFEE}Black Data Destruction{0xFFEE}'+BR+
           'apagará todos os'+BR+
           'dados no'+BR+
           '{0xFFEE}Mundo Digital{0xFFEE}…'+BR+
           'Com o próximo ataque, sua'+BR+
           'existência…')

p.write_text(
    '\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n',
    encoding='utf-8',
)
print('corrigido', len(novos), 'entradas')
