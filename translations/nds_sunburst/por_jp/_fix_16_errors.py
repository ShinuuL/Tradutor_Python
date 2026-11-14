import json, pathlib, re

# Fixes specific para cada entrada com erro
fixes = {
    (49, 28): "Inevitavelmente,… o programa de{BR}vacinação…foi desenvolvido por Dr. Kirschner…",
    (49, 43): "Se possível… eu gostaria de…{BR}parece que um novo Tamer se{BR}tornou membro da Kurolon…{BR}Shopping…primeiro temos que{BR}parar a contagem regressiva…mas{BR}precisamos do chefe da{BR}Kurolon Shopping…",
    (49, 51): "{0xFFED}Nós também… recebemos{BR}uma missão…acabamos de conversar com o Spike… e com os outros…",
    (49, 79): "{0xFFEE}Nós da Kurolon{BR}Shopping…se aceitarmos o{BR}trabalho…faremos qualquer{BR}coisa…o que você quiser…{BR}restauração da Center Bridge…",
    (49, 158): "Você acredita na visão…{BR}mundo onde humanos e Digimon{BR}vivem em paz…",
    (49, 168): "hum… parece que não é inimigo…{BR}Gaiooumon…vou ouvir o que ele diz…",
    (49, 174): "{0xFFEE}Não vou ser enganado…{0xFFEE}{BR}CITY…querem nos pegar…",
    (49, 175): "{0xFFEE}{0xFFEE}Capitão… não se deixe enganar…{0xFFEE}{0xFFEE}{BR}este cara é assustador…",
    (49, 176): "só porque você é um Tamer da{BR}União…não acha que pode me{BR}enganar…nós somos os piores{BR}Digimon… enganamos até o{BR}fim…",
    (50, 181): "Quem destruiu a CITY… quem é{BR}aquele cara…não perdoarei… vou morder ele…",
    (51, 85): "{0xFFED}…você fez um ótimo{BR}trabalho…graças a você, todos{BR}foram salvos…",
    (51, 111): "Todo mundo…ficou muito animado…{BR}é assim mesmo…não é estranho se animar…",
    (51, 127): "só porque você é um Tamer da{BR}União…não acha que pode me{BR}enganar…nós somos os piores{BR}Digimon…",
    (51, 130): "Não suba na cabeça ou fique{BR}satisfeito com isso…continue{BR}buscando mais… e se esforce…{0x0133}",
    (51, 161): "{0xFFEE}Aqui é a Shine Square…{BR}conecta com a Shine Hall…{0xFFEE} {0xFFEE}{0xFFEE}",
    (51, 163): "{0xFFED}Aqui é o Shine Gate…{BR}a entrada da CITY…{0xFFEE}",
}

for (g, i), new_pt in fixes.items():
    path = 'translations/nds_sunburst/por_jp/g%d.jsonl' % g
    lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
    found = False
    out = []
    for line in lines:
        if not line.strip():
            out.append(line)
            continue
        r = json.loads(line)
        if r['g'] == g and r['i'] == i:
            r['pt'] = new_pt
            found = True
        out.append(json.dumps(r, ensure_ascii=False))
    if found:
        pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
        print('g%d i%d: corrigido' % (g, i))
    else:
        print('g%d i%d: NAO ENCONTRADO' % (g, i))
