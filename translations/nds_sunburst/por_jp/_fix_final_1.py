import json, pathlib

path = 'translations/nds_sunburst/por_jp/g49.jsonl'
lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
found = False
out = []
for line in lines:
    if not line.strip():
        out.append(line)
        continue
    r = json.loads(line)
    if r['g'] == 49 and r['i'] == 51:
        r['pt'] = '{0xFFED}Nós também… missão recebida…{BR}acabamos de conversar com o Spike…'
        found = True
    out.append(json.dumps(r, ensure_ascii=False))
if found:
    pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
    print('g49 i51: corrigido')
else:
    print('g49 i51: NAO ENCONTRADO')
