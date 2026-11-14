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
        # Extrair número do índice (ex: "i4" -> 4)
        idx_clean = idx_str.lstrip('i').split(':')[0]
        try:
            i = int(idx_str)
        except ValueError:
            print(f"SKIP: idx_str='{idx_str}'")
            continue
        todos[i] = pt

lotes = []
for i in sorted(todos.keys()):
    jp = unicos.get((50, i))
    if jp is None:
        print(f"AVISO: g50 i{i} não encontrado")
        continue
    lotes.append({'g': 50, 'i': i, 'jp': jp, 'pt': todos[i]})

lotes.sort(key=lambda r: r['i'])
pathlib.Path('translations/nds_sunburst/por_jp/g50.jsonl').write_text(
    '\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n',
    encoding='utf-8')
print('montado g50 com', len(lotes), 'entradas')
