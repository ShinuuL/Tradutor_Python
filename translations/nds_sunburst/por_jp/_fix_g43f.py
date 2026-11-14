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
    if i in (60,62,64,72,75,80,83,91,97,101,103,107,109,111,114,123,148,153,173,174,178,179,185,186,188,197):
        novos[i] = r

BR = '{BR}'

# i60: remover linha vazia (linha 3)
r = novos[60]
r['pt'] = ('Primeiro, precisamos agir'+BR+
           'com cautela.… Ah, antes disso…'+BR+
           'Fazer uma chamada de emergência para'+BR+
           'a {0xFFEE}Center Bridge{0xFFEE}…'+BR+
           'e reunir os membros da'+BR+
           '{0xFFEE}Light Fang{0xFFEE}。')

# i62: encurtar linha 1
r = novos[62]
r['pt'] = ('Ei, vocês. Algo grave'+BR+
           'está acontecendo。。')

# i64: encurtar linha 1
r = novos[64]
r['pt'] = ('De qualquer modo. Algo grave'+BR+
           'está acontecendo。')

# i72: adicionar {0xFFEE} faltando
r = novos[72]
r['pt'] = ('Uma chamada de emergência'+BR+
           'da Union chegou ao meu'+BR+
           '{0xFFEE}DigiVice{0xFFEE}.…'+BR+
           'Todos os membros da'+BR+
           '{0xFFEE}Night Crow{0xFFEE} se'+BR+
           'reunam na'+BR+
           '{0xFFEE}Center Bridge{0xFFEE}。'+BR+
           'O {0xFFEE}Sunshine City{0xFFEE}…')

# i75: remover linha vazia, 4 linhas
r = novos[75]
r['pt'] = ('Glare…'+BR+BR+
           'Eles estão apenas sendo'+BR+
           'manipulados pelo {0xFFEE}Chrono Data{0xFFEE}。')

# i80: remover linha vazia (linha 6)
r = novos[80]
r['pt'] = ('Sim… Assim que a ponte'+BR+
           'for conectada, os'+BR+
           '{0xFFEE}Night Crow{0xFFEE} vão'+BR+
           'invadir a'+BR+
           '{0xFFEE}Sunshine City{0xFFEE}…'+BR+
           'Isso seria algo grave…')

# i83: encurtar linha 5
r = novos[83]
r['pt'] = ('Hum… Bem…'+BR+
           'Desta vez, especialmente…'+BR+
           'Vou fazer de graça…'+BR+
           'Se perderem antes do'+BR+
           'pagamento, é um problema…')

# i91: adicionar tags {0xFFEE} e {0xFFED} faltando
r = novos[91]
r['pt'] = ('Então, Darkdramon… vocês ficam com'+BR+
           'o programa de bloqueio da'+BR+
           '{0xFFEE}Center Bridge{0xFFEE}. Sayó, você'+BR+
           'se houver alguma nova'+BR+
           'atividade dos'+BR+
           '{0xFFEE}Night Crow{0xFFEE}, entre em'+BR+
           'contato imediatamente. E então'+BR+
           'você vigia a'+BR+
           '{0xFFEE}Center Bridge{0xFFEE}, {0xFFED}。')

# i97: remover linha vazia (linha 2)
r = novos[97]
r['pt'] = ('Darkdramon…'+BR+
           'Como está？'+BR+
           'Vai dar certo？')

# i101: 2 linhas
r = novos[101]
r['pt'] = ('Então, Sayó… Vamos à'+BR+
           '{0xFFEE}Center Bridge{0xFFEE}？')

# i103: 2 linhas
r = novos[103]
r['pt'] = ('Então… Então, {0xFFED}… Vou à'+BR+
           '{0xFFEE}Center Bridge{0xFFEE}…')

# i107: 2 linhas
r = novos[107]
r['pt'] = ('Tudo… Nas mãos do'+BR+
           '{0xFFEE}Night Crow{0xFFEE}…')

# i109: 2 linhas
r = novos[109]
r['pt'] = ('{0xFFEE}Digital{0xFFEE}… O que o'+BR+
           '{0xFFEE}Night Crow{0xFFEE} tem…')

# i111: remover linha vazia (linha 2)
r = novos[111]
r['pt'] = ('Deixe comigo, irmão。'+BR+
           'Meu programa de bloqueio é'+BR+
           'invencível. Eles não vão'+BR+
           'conseguir derrubá-lo。')

# i114: adicionar tags {0xFFEE} faltando
r = novos[114]
r['pt'] = ('Claro. De boas。…'+BR+
           'Como a {0xFFEE}DigiVice{0xFFEE} da Sayó já'+BR+
           'tinha o endereço da'+BR+
           '{0xFFEE}DarkMoon City{0xFFEE},…'+BR+
           'esse nível de sistema é…'+BR+
           'fácil de quebrar。')

# i123: adicionar tags {0xFFEE} faltando
r = novos[123]
r['pt'] = ('Então, Sayó. Dê a'+BR+
           'sua {0xFFEE}DigiVice{0xFFEE} para o'+BR+
           '{0xFFED}. Sem ela, não'+BR+
           'conseguirei acessar o portal'+BR+
           'que eu criei。')

# i148: adicionar {0xFFEE} fechando
r = novos[148]
r['pt'] = ('Um programa de proteção foi'+BR+
           'instalado na'+BR+
           '{0xFFEE}Center Bridge{0xFFEE}.…'+BR+
           'O comando de exclusão do'+BR+
           '{0xFFEE}Chaos Block{0xFFEE} está'+BR+
           'bloqueado… Se continuar assim, nosso'+BR+
           'esquadrão de ataque… O'+BR+
           '{0xFFEE}Shine Center{0xFFEE}')

# i153: adicionar tags {0xFFEE} faltando
r = novos[153]
r['pt'] = ('Portanto, vamos excluir você。'+BR+
           'Controlar a MegaEvolução dos'+BR+
           'Digimon é…'+BR+
           'Nós somos…'+BR+
           'os {0xFFEE}Black Data{0xFFEE}。…'+BR+
           'Desapareçam。…'+BR+
           '{0xFFEE}Realização{0xFFEE}…')

# i173: remover linha vazia (linha 2)
r = novos[173]
r['pt'] = ('{0xFFED}…'+BR+
           'Vou deixar tudo'+BR+
           'para você. Conte com você。')

# i174: remover linhas vazias (2 e 8)
r = novos[174]
r['pt'] = ('{0xFFED}…'+BR+
           'O destino de todos os'+BR+
           'seres que vivem no'+BR+
           '{0xFFEE}Mundo Digital{0xFFEE} está'+BR+
           'em suas mãos. Não perca…'+BR+
           'E isto…'+BR+
           'Sobraram apenas 3,'+BR+
           'leve consigo。')

# i178: 6 linhas
r = novos[178]
r['pt'] = ('Uoooo…'+BR+
           'Veja… este poder…'+BR+
           'Esta energia que transborda'+BR+
           'de todo o corpo…'+BR+
           'Este é o poder de'+BR+
           '{0x010E}{0x010F}… Fuhahahah。')

# i179: adicionar tags {0xFFEE} faltando
r = novos[179]
r['pt'] = ('Bem-vindo, {0xFFED}…'+BR+
           'Estávamos esperando…'+BR+
           'Por que um'+BR+
           '{0xFFEE}Real Being{0xFFEE} como você'+BR+
           'se opõe a nós, que somos'+BR+
           'existências divinas no'+BR+
           '{0xFFEE}Mundo Digital{0xFFEE}？'+BR+
           'Ainda não entendo, mas…'+BR+
           'Mas agora…')

# i185: 4 linhas
r = novos[185]
r['pt'] = ('Vamos, receba isto…'+BR+
           'O {0xFFEE}Black Data Destruction{0xFFEE} de'+BR+
           '{0x010E}{0x010F} para o'+BR+
           '{0x0110}{0x0111}…')

# i186: adicionar {0xFFEE} faltando
r = novos[186]
r['pt'] = ('Hohoho… Como esperado, você'+BR+
           'também pode resistir…'+BR+
           'O {0xFFEE}Black Data Destruction{0xFFEE}'+BR+
           'apagará todos os'+BR+
           'dados no'+BR+
           '{0xFFEE}Mundo Digital{0xFFEE}…'+BR+
           'Com o próximo ataque, sua'+BR+
           'existência…')

# i188: 3 linhas
r = novos[188]
r['pt'] = ('Desapareçam…'+BR+
           'Diante de nós…'+BR+
           '{0xFFEE}Black Data Destruction{0xFFEE}…')

# i197: adicionar {0xFFEE} fechando
r = novos[197]
r['pt'] = ('…Nosso plano…'+BR+
           'acabou aqui…'+BR+
           'Nós, os {0xFFEE}Black Data{0xFFEE},'+BR+
           'o'+BR+
           '{0xFFEE}Grimmon{0xFFEE}…'+BR+
           '…não aguentou…'+BR+
           '…'+BR+
           '…'+BR+
           '…o'+BR+
           '{0xFFEE}Black Data{0xFFEE}…')

p.write_text(
    '\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n',
    encoding='utf-8',
)
print('corrigido', len(novos), 'entradas')
