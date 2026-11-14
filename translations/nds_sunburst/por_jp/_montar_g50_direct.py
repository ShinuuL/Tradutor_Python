import json, pathlib

unicos = {}
for line in pathlib.Path('reports/nds_sunburst/unicos.jsonl').read_text(encoding='utf-8').splitlines():
    if not line.strip(): continue
    r = json.loads(line)
    unicos[(r['g'], r['jp'])] = r['i']

todos = {}
for f in sorted(pathlib.Path('translations/nds_sunburst/por_jp').glob('_g50_*.tsv')):
    for l in f.read_text(encoding='utf-8').splitlines():
        if not l.strip() or '|' not in l: continue
        parts = l.split('|', 1)
        idx_str = parts[0]
        pt = parts[1].replace('|', '︳').replace('>','').replace('{','').replace('}','').replace('的','').replace('?','？')
        todos[idx_str] = pt

lotes = []
for idx_str, pt in todos.items():
    # Tentar encontrar o jp correspondente nos unicos para g50
    jp = None
    for l2 in pathlib.Path('reports/nds_sunburst/unicos.jsonl').read_text(encoding='utf-8').splitlines():
        if not l2.strip(): continue
        r2 = json.loads(l2)
        if r2['g'] == 50 and r2['jp'] == idx_str:
            jp = r2['jp']
            break
    if jp is None:
        print(f"AVISO: g50 idx='{idx_str}' não encontrado no unicos")
        continue
    lotes.append({'g': 50, 'i': unicos.get((50, jp), 0), 'jp': jp, 'pt': pt})

lotes.sort(key=lambda r: r['i'])
pathlib.Path('translations/nds_sunburst/por_jp/g50.jsonl').write_text(
    '\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n',
    encoding='utf-8')
print('montado g50 com', len(lotes), 'entradas')
