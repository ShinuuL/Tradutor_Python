import json, pathlib

fixes = {
    (49, 23): "Entendi…",
    (49, 82): "Bem,… entre em contato…",
    (49, 110): "E agora, chefe？",
    (49, 142): "Entendi…",
    (49, 158): "Você acredita na visão…{BR}mundo onde humanos e Digimon vivem em paz…",
    (49, 174): "{0xFFEE}Não vou ser enganado…{0xFFEE}{BR}CITY…querem nos pegar…{0xFFEE}",
    (49, 175): "{0xFFEE}Capitão… não se deixe enganar…{BR}este cara é assustador…{0xFFEE}",
    (50, 37): "Ofanimon…nós também…{BR}vamos ao Chaos Brain…{BR}não podemos deixar assim…{BR}{0xFFEE}{0xFFEE}",
    (50, 130): "Não suba na cabeça…{BR}isso…continue buscando mais…{BR}se esforce…",
    (51, 190): "{0x012B}Todos Mega Evoluíram…{BR}são o mesmo estágio que eu…",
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
