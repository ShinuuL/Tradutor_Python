import json, pathlib

fixes = {
    (49, 43): "Se possível… eu gostaria de…{BR}parece que um novo Tamer se{BR}tornou membro{0xFFEE}{0xFFEE}da Kurolon Shopping…{BR}primeiro temos que{BR}parar a contagem regressiva…{BR}ou precisamos do chefe da{0xFFEE}{0xFFEE}Kurolon Shopping…",
    (49, 51): "{0xFFED}Nós também… recebemos uma missão…{BR}acabamos de conversar com o Spike…",
    (49, 79): "{0xFFEE}{0xFFEE}Nós da Kurolon Shopping…{0xFFEE}{0xFFEE}{BR}se aceitarmos o trabalho…{BR}faremos qualquer coisa…{BR}o que você quiser…{0xFFEE}{0xFFEE}",
    (49, 158): "Você acredita na visão de um{BR}mundo onde humanos e Digimon vivem em paz…",
    (51, 85): "Cuide bem…{BR}Vá。…{BR}MirageGaogamonBM.",
    (51, 111): "O último convidado。…{BR}Lutador Kogure。…{BR}Por favor。",
    (51, 127): "Com isso, a exibição de hoje{BR}termina。…{BR}Obrigado a todos por assistirem…",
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
