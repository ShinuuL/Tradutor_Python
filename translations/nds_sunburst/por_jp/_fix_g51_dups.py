import json, pathlib

path = 'translations/nds_sunburst/por_jp/g51.jsonl'
lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
seen = {}
out = []
for line in lines:
    if not line.strip():
        continue
    r = json.loads(line)
    key = r['i']
    if key in seen:
        print('Duplicata removida: g51 i%d' % key)
    else:
        seen[key] = True
        out.append(json.dumps(r, ensure_ascii=False))

out.sort(key=lambda l: json.loads(l)['i'])
pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
print('g51.jsonl: %d entradas (duplicatas removidas)' % len(out))
