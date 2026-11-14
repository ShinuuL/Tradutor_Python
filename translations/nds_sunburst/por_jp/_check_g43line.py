import json, pathlib
lotes = [json.loads(l) for l in pathlib.Path('translations/nds_sunburst/por_jp/g43.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
r = lotes[160]
print('jp:', r['jp'])
print('pt:', r['pt'])
