import json, pathlib

# Carregar unicos para g50
unicos = {}
for line in pathlib.Path('reports/nds_sunburst/unicos.jsonl').read_text(encoding='utf-8').splitlines():
    if not line.strip(): continue
    r = json.loads(line)
    if r['g'] == 50:
        unicos[r['jp']] = r['i']

todos = {}
for f in sorted(pathlib.Path('translations/nds_sunburst/por_jp').glob('_g50_*.tsv')):
    for l in f.read_text(encoding='utf-8').splitlines():
        if not l.strip() or '|' not in l: continue
        parts = l.split('|', 1)
        jp_str = parts[0]
        pt = parts[1].replace('|', '︳').replace('>','').replace('{','').replace('}','').replace('的','').replace('?','？')
        todos[jp_str] = pt

lotes = []
for jp_str, pt in todos.items():
    i = unicos.get(jp_str)
    if i is None:
        print(f"AVISO: g50 jp não encontrado: {jp_str[:50]}")
        continue
    lotes.append({'g': 50, 'i': i, 'jp': jp_str, 'pt': pt})

lotes.sort(key=lambda r: r['i'])
pathlib.Path('translations/nds_sunburst/por_jp/g50.jsonl').write_text(
    '\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n',
    encoding='utf-8')
print('montado g50 com', len(lotes), 'entradas')
