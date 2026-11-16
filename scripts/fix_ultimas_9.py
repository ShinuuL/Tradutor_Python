import json, pathlib

fixes = {
    (45, 2): "VENCEDOR〜〜O da Union。…{BR}O {0xFFED}",
    (45, 21): "VENCEDOR〜〜O da Union。…{BR}O {0xFFED}",
    (45, 49): "VENCEDOR〜〜O da Union。…{BR}Não {0xFFED}",
    (45, 52): "O que você está dizendo？…{BR}O é {0xFFED}",
    (46, 15): "{0xFFED}Hmm… …Eu confio{BR}em você…Mas{BR}{0xFFEE}{0xFFEE}",
    (46, 31): "{0xFFEE}O daNight Crow。…{BR}Vamos lutar。{0xFFEE}{0xFFED}",
    (46, 34): "VENCEDOR〜〜O daNight Crow。…{BR}O {0xFFEE}{0xFFEE}{0xFFED}{BR}{0xFFEE}{0xFFEE}{BR}{0xFFED}{BR}{0xFFEE}{0xFFEE}{0xFFED}",
    (46, 98): "{0xFFED}Eh？ …está com sono？…{BR}ah…Hoje{BR}{0xFFEE}{0xFFEE}",
    (46, 140): "{0xFFED}〜 Newton〜{BR}a Capitã Julia está",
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
