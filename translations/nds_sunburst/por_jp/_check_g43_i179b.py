import json, pathlib
p43 = pathlib.Path('translations/nds_sunburst/por_jp/g43.jsonl')
lotes43 = [json.loads(l) for l in p43.read_text(encoding='utf-8').splitlines() if l.strip()]
for r in lotes43:
    if r['pt'].startswith('Bem-vindo'):
        print('PT atual:', repr(r['pt']))
        break
