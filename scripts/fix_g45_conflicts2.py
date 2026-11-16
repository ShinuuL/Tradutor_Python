import json, pathlib

path = 'translations/nds_sunburst/por_jp/g45.jsonl'
lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
out = []
fixed = 0
for line in lines:
    if not line.strip():
        out.append(line)
        continue
    r = json.loads(line)
    jp = r.get('jp', '')
    if jp.startswith('これで ほんじつのエキシビジョン'):
        r['pt'] = 'Com isso, a exibição de hoje{BR}termina。…{BR}Obrigado a todos por assistirem…'
        fixed += 1
    out.append(json.dumps(r, ensure_ascii=False))

pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
print('g45.jsonl: %d entradas corrigidas' % fixed)
