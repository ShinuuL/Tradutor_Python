import json, pathlib

path = 'translations/nds_sunburst/por_jp/g51.jsonl'
lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
out = []
fixed = 0
for line in lines:
    if not line.strip():
        out.append(line)
        continue
    r = json.loads(line)
    if r['i'] == 85:
        # JP has {BR}{BR} (empty line), so PT must match
        r['pt'] = 'Cuide bem…{BR}{BR}Vá。…{BR}MirageGaogamonBM.'
        fixed += 1
    out.append(json.dumps(r, ensure_ascii=False))

out.sort(key=lambda l: json.loads(l)['i'])
pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
print('g51.jsonl: %d entradas corrigidas' % fixed)
