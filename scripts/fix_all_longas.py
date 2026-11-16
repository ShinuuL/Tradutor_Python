import json, pathlib

fixes = {
    # g45
    (45, 53): "Ora… {0xFFED} é o{BR}representante da{BR}{0xFFEE}Light Fang{0xFFEE}.",
    (45, 74): "Então o Fasecomon estará{BR}comendo lanches na frente do{BR}{0xFFEE}DigiFarm PC{0xFFEE}。",
    (45, 78): "A configuração aqui também{BR}está pronta, Puu。…{BR}Uhuuu, Puu…{BR}Meu primeiro{BR}Farm, Puu",
    (45, 80): "Agora é juntar muitos bits{BR}e comprar o{BR}{0xFFEE}Map Board{0xFFEE}… ou{BR}comprar os{BR}{0xFFEE}Farm Goods{0xFFEE}…{BR}Então o Fasecomon vai{BR}comer lanches de novo…",
    (45, 91): "{0xFFEE}O exame de Bronze da Prata{BR}será feito por mim。…{BR}Mostre o seu valor。…{BR}Não gosto de{BR}Mega fraco…{0xFFEE}",
    (45, 107): "Incrível…{BR}Se houver Tamer como você,…{BR}o futuro da{BR}{0xFFEE}Night Crow{0xFFEE}{BR}está em boas mãos.",
    (45, 108): "A partir de hoje você é um{BR}Tamer Ouro。…{BR}Continue se esforçando no{BR}Mega e acima。",
    (45, 136): "Não dá。…{BR}Vocês estão muito{BR}relaxados。…{BR}Vou fazer um treino{BR}secreto para vencer a{BR}{0xFFEE}Light Fang{0xFFEE}.",
    (45, 138): "Vamos também mais fundo,{BR}Newton e os outros。…{BR}Não fiquem para trás。",
    (45, 141): "{0xFFEE}Hum… O LIGRE{BR}Tamer Ouro está mais fundo…{BR}…então não posso ir{BR}para o Mega e acima daqui…{0xFFEE}",
    (45, 145): "É por isso que estou dizendo。…{BR}Escolha a com o botão de luta。{BR}Cuidado com o MP{BR}do Digimon e o custo de。",
    (45, 158): "{0xFFED}Cuidado, 。…{BR}Se receber dano…Use o item{BR}de recuperação de HP no menu{BR}de itens。…{BR}Se usar muito, use item{BR}de recuperação de MP。",
    (45, 171): "Panch e Guts, se{BR}esforcem。 Vocês são{BR}membros da{BR}{0xFFEE}Night Crow{0xFFEE}.",

    # g46
    (46, 3): "{0xFFEE}O Torneio Normal do Grupo A…{BR}Nós, da{BR}Night Crow vencemos.…{BR}Bem feito, 。…{BR}Mas o Grupo B{BR}foi derrotado pela{BR}Light Fang…{BR}Eles também…{BR}…{BR}Cuidado, 。",
    (46, 30): "{0xFFEE}Com a vitória do{BR}Normal Tournament…{BR}vamos ganhar ímpeto para{BR}o Torneio Bronze de{BR}amanhã…{BR}A vitória da{BR}Night Crow.{0xFFEE}",
    (46, 34): "VENCEDOR〜〜{BR}O  daNight Crow。…{BR}O campeão do{BR}Normal Tournament é o{BR}daNight Crow。…{BR}CONGRATULATION。",
    (46, 45): "Obrigado… Foi uma{BR}batalha espetacular。…{BR}Mais uma vez…{BR}mostrou a verdadeira{BR}força da{BR}{0xFFEE}Night Crow{0xFFEE}.",
    (46, 51): "Bem… já está na hora de{BR}voltar para a{BR}Sunshine City…{BR}Estou ansioso pelo{BR}Torneio Bronze de{BR}amanhã。",
    (46, 56): "Você teve algo com{BR}aquele cara de antes？{BR}Capitã Julia？",
    (46, 69): "O poder misterioso que{BR}ameaça os Digimon selvagens…{BR}Se algo assim acontecer no{BR}intercâmbio…{BR}se algo assim acontecer no{BR}Digi Coliseum…vai ser um{BR}grande problema。",
    (46, 75): "Os caras da{BR}{0xFFEE}Light Fang{0xFFEE} também…{BR}ficariam surpresos。…{BR}Se você é assim,…{BR}com certeza se tornará um{BR}grande Tamer。",
    (46, 79): "Ei, {0xFFED}… você recebeu{BR}a recompensa da luta, não？",
    (46, 84): "Tch.…{BR}a Dorothy também não pôde ir{BR}ao Grupo A…",
    (46, 85): "Não tem problema。…{BR}o representante do Grupo A{BR}era o {0xFFED}.",
    (46, 93): "{0xFFEE}Depois, vá à{BR}Farm Shop…{BR}com o Cartão de Fazenda{BR}Farm…{BR}pegue um Fazenda, Puu。{0xFFEE}",
    (46, 94): "Quero acessar o{BR}{0xFFEE}DigiFarm PC{0xFFEE}… para o{BR}{0xFFEE}Farm{0x0137}{0xFFEE}…{BR}Estou ansioso, Puu。…{BR}me deixe acessar logo, Puu",
    (46, 99): "{0xFFED}。…{BR}Bom trabalho hoje, Puu…{BR}durma bem, Puu…{BR}continue se esforçando a partir{BR}de amanhã, Puu",
    (46, 103): "De verdade.…{BR}se eu pudesse participar…{BR}eu também me daria bem。…{BR}…mas era isso que deveria ter acontecido",
    (46, 104): "{0xFFEE}Quando se trata do Bronze da{BR}Light Fang…é o Gaou e a{BR}Layla…{0xFFEE}{0xFFEE}{0xFFEE}",
    (46, 105): "{0xFFEE}Depois de amanhã é o{BR}Torneio Prata…{BR}se eu pegar o Gideon da{BR}Light Fang… o que farei…{0xFFEE}",
    (46, 107): "Ei, bom trabalho…{BR}a Guarda da CITY também{BR}está ocupada",
    (46, 111): "{0xFFEE}O Torneio Normal desta vez…{BR}foi bem agitado, né…{0xFFEE}",
    (46, 120): "Adiante é a {0xFFEE}DarkMoon City{0xFFEE}…{BR}não vou deixar tipos{BR}suspeitos passarem。",
    (46, 124): "A segurança da CITY foi atacada{BR}por um vírus…{BR}todo mundo da CITY{BR}virou Digitama…{BR}a segurança do lar também{BR}foi infectada por um vírus…{BR}o Digimon do {0xFFED}…{BR}virou um In-Training…{BR}",
    (46, 125): "{0xFFEE}A segurança do Tamer Home é rigorosa, mas…{BR}a CITY deve estar em uma{BR}situação ainda pior, Puu…{BR}se assim for, a{BR}Farm Shop também…{BR}pode estar aberta ou é suspeita, Puu…{0xFFEE}",
    (46, 127): "Vamos dar uma olhada na{BR}CITY primeiro, Puu…{BR}se o HP ou MP diminuir…{BR}volte para o lar…{BR}pode se recuperar, Puu{BR}portanto, vá com frequência…{BR}veja o rosto do{BR}Fasecomon…{BR}e volte, Puu。",
    (46, 142): "Além disso, a{BR}{0xFFEE}Center Bridge{0xFFEE} também não{BR}consegue se comunicar{BR}{0xFFEE}Sunshine{0xFFEE} e a{BR}{0xFFEE}DarkMoon{0xFFEE} estão completamente{BR}cortadas",
    (46, 143): "Os únicos lugares que{BR}conseguiram restaurar o link{BR}entre a CITY e a{BR}{0xFFEE}Digi Area{0xFFEE} são…{BR}{0xFFEE}Underground Tunnel{0xFFEE}{BR}{0xFFEE}Chip Forest{0xFFEE}{BR}{0xFFEE}Thriller Ruins{0xFFEE}{BR}de 3 só.",
    (46, 145): "Então, {0xFFED}…{BR}novamente, conto com você…{BR}vá investigar o{BR}{0xFFEE}Underground Tunnel{0xFFEE}…{BR}tenha cuidado…",
    (46, 156): "Lá fora é perigoso…{BR}fazer algo louco me{BR}preocupa…{BR}esperando que os 3 Megas{BR}estejam bem…{BR}mas né…",
    (46, 162): "Ei, vocês。…{BR}o que estão fazendo？…{BR}não sabemos o que está{BR}acontecendo lá fora…{BR}é perigoso.",
    (46, 163): "Vocês…{BR}estão subestimando o Eu-sama？…{BR}com esse braço de vocês, pensavam{BR}em me derrotar？…{BR}{0xFFEE}Underground Tunnel{0xFFEE} de{BR}{0xFFEE}Leamon-sama{0xFFEE}…{BR}também fui subestimado…{BR}vo",
    (46, 174): "O que é você…？…{BR}você quer lutar contra o{BR}Leamon-sama？…{BR}alguém como você acha que{BR}pode me derrotar？",
    (46, 179): "Você está me subestimando。…{BR}vou transformar todos vocês{BR}em picadinho…",
    (46, 180): "{0xFFED}…{BR}não sabemos o que vai acontecer{BR}daqui em diante…{BR}seja forte e se esforce…{BR}estou contando com você",
    (46, 190): "Então…{BR}Panch Guts Parone{BR}por causa disso de agora…{BR}como compensação pelo incômodo{BR}que causaram…{BR}ajudem na verificação do{BR}sistema…{BR}{0xFFED} Newton{BR}façam também o de Dorothy…",
}

path = 'translations/nds_sunburst/ptbr.jsonl'
lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
fixed = 0
out = []
for line in lines:
    if not line.strip():
        out.append(line)
        continue
    r = json.loads(line)
    key = (r.get('group'), r.get('index'))
    if key in fixes:
        r['pt'] = fixes[key]
        fixed += 1
    out.append(json.dumps(r, ensure_ascii=False))

pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
print('Entradas corrigidas: %d de %d' % (fixed, len(fixes)))
