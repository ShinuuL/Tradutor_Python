import json, pathlib

fixes = {
    (45, 2): "VENCEDOR〜〜O da Union。…{BR}O {0xFFED}{BR}{0xFFED}{BR}{0xFFED}",
    (45, 21): "VENCEDOR〜〜O da Union。…{BR}O {0xFFED}{BR}{0xFFED}{BR}{0xFFED}",
    (45, 49): "VENCEDOR〜〜O da Union。…{BR}Não {0xFFED}{BR}{0xFFED}",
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
