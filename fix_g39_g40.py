import json, pathlib

fixes = {
    (39, 63): "Então…{BR}{0xFFEE}Iniciando o exame de Tamer Ouro{0xFFEE}。{BR}READY… GO…",
    (39, 173): "Vai para o{BR}{0xFFEE}Battle Stage{0xFFEE}… Sua preparação está pronta？",
    (39, 174): "Sim{BR}vou para o{0xFFEE}Battle Stage{0xFFEE}。",
    (40, 27): "{0xFFED}, quando isso acontecer,{BR}vá calmamente para o{BR}{0xFFEE}Tamer Home{0xFFEE}…{BR}e descanse。…{BR}Isso é o melhor。",
    (40, 68): "Ei, você。…{BR}quem é você？…{BR}está muito suspeito。",
    (40, 115): "Pessoal…{BR}desculpem por fazerem isso por conta própria…{BR}mas estamos bem…",
}

for (g, i), new_pt in fixes.items():
    path = 'translations/nds_sunburst/ptbr.jsonl'
    lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
    found = False
    out = []
    for line in lines:
        if not line.strip():
            out.append(line)
            continue
        r = json.loads(line)
        if r.get('group') == g and r.get('index') == i:
            r['pt'] = new_pt
            found = True
        out.append(json.dumps(r, ensure_ascii=False))
    if found:
        pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
        print('mapa g%d i%d: corrigido' % (g, i))
    else:
        print('mapa g%d i%d: NAO ENCONTRADO' % (g, i))
