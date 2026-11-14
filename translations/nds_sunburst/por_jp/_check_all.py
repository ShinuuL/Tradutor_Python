import json, pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp')
for f in sorted(p.glob('g*.jsonl')):
    for i, l in enumerate(f.read_text(encoding='utf-8').splitlines()):
        if not l.strip(): continue
        try:
            r = json.loads(l)
            pt = r.get('pt')
            if not isinstance(pt, str):
                print(f.name, 'linha', i, 'pt tipo:', type(pt), 'valor:', pt)
        except Exception as e:
            print(f.name, 'linha', i, 'erro json:', e)
print('verificacao concluida')
