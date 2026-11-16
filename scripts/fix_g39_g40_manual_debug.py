import json, pathlib

fixes = {
    (39, 63): "Então…{BR}{0xFFEE}Iniciando o exame de Tamer Ouro{0xFFEE}。{BR}READY… GO…",
    (39, 173): "Vai para o{0xFFEE}Battle Stage{0xFFEE}…{BR}Sua preparação está pronta？",
    (39, 174): "Sim{BR}vou para o{0xFFEE}Battle Stage{0xFFEE}。",
    (40, 27): "{0xFFED}, quando isso acontecer,{BR}vá calmamente para o{0xFFEE}Tamer Home{0xFFEE}…{BR}e descanse。…{BR}Isso é o melhor。",
    (40, 68): "Ei, você。…{BR}quem é você？…está muito suspeito.？",
    (40, 115): "Pessoal…{BR}desculpem por isso…{BR}mas estamos bem…",
}

path = 'translations/nds_sunburst/ptbr.jsonl'
lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
print('Total de linhas no arquivo:', len(lines))
fixed = 0
out = []
found_keys = set()
for line in lines:
    if not line.strip():
        out.append(line)
        continue
    r = json.loads(line)
    key = (r.get('group'), r.get('index'))
    if key in fixes:
        found_keys.add(key)
        print('Encontrada: g%d i%d' % key)
        r['pt'] = fixes[key]
        fixed += 1
    out.append(json.dumps(r, ensure_ascii=False))

print('Chaves encontradas:', found_keys)
print('Chaves não encontradas:', set(fixes.keys()) - found_keys)
print('Entradas corrigidas: %d' % fixed)

pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
