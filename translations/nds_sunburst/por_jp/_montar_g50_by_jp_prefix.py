import json, pathlib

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
        idx_str = parts[0]
        jp_pt = parts[1]
        
        # Tentar encontrar o maior prefixo que corresponde a um JP no unicos
        jp_found = None
        for end in range(len(jp_pt), 0, -1):
            candidate = jp_pt[:end]
            if candidate in unicos:
                jp_found = candidate
                break
        
        if jp_found:
            pt = jp_pt[len(jp_found):]
            todos[jp_found] = pt
        else:
            print(f"AVISO: g50 jp não encontrado: {jp_pt[:50]}")

lotes = []
for jp_str, pt in todos.items():
    i = unicos.get(jp_str)
    lotes.append({'g': 50, 'i': i, 'jp': jp_str, 'pt': pt})

lotes.sort(key=lambda r: r['i'])
pathlib.Path('translations/nds_sunburst/por_jp/g50.jsonl').write_text(
    '\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n',
    encoding='utf-8')
print('montado g50 com', len(lotes), 'entradas')
