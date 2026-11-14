import json, pathlib

fixes = {
    (49, 28): "Inevitavelmente,… o programa de{BR}vacinação…foi desenvolvido por Dr. K…",
    (49, 43): "Se possível… eu gostaria de…{BR}parece que um novo Tamer se{BR}tornou membro da Kurolon…{BR}Shopping…primeiro temos que{BR}parar a contagem…{BR}precisamos do chefe da{BR}Kurolon Shopping…",
    (49, 51): "{0xFFED}Nós também… recebemos uma missão…{BR}acabamos de conversar com o Spike… e com os outros…",
    (49, 79): "{0xFFEE}{0xFFEE}Nós da Kurolon Shopping…{0xFFEE}{0xFFEE}{BR}se aceitarmos o trabalho…{BR}faremos qualquer coisa…{0xFFEE}{0xFFEE}",
    (49, 158): "Você acredita na visão de um{BR}mundo onde humanos e Digimon vivem em paz…",
    (49, 176): "só porque você é um Tamer da União…{BR}não acha que pode me enganar…{BR}nós somos os piores Digimon…{BR}enganamos até o fim…",
    (50, 181): "Quem destruiu a CITY… quem é{BR}aquele cara…não perdoarei… vou morder ele…",
    (51, 127): "só porque você é um Tamer da União…{BR}não acha que pode me enganar…{BR}nós somos os piores Digimon…",
    (51, 130): "Não suba na cabeça ou fique{BR}satisfeito com isso…continue{BR}buscando mais… e se esforce…{0x0133}",
    (51, 161): "{0xFFEE}Aqui é a Shine Square…{BR}conecta com a Shine Hall…{0xFFEE} {0xFFEE}{0xFFEE}",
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
