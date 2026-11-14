import json, pathlib

unicos = {}
for line in pathlib.Path('reports/nds_sunburst/unicos.jsonl').read_text(encoding='utf-8').splitlines():
    if not line.strip():
        continue
    r = json.loads(line)
    unicos[(r['g'], r['jp'])] = r['i']

todos = {}
for f in sorted(pathlib.Path('translations/nds_sunburst/por_jp').glob('_g49_*.tsv')):
    for l in f.read_text(encoding='utf-8').splitlines():
        if not l.strip() or '|' not in l:
            continue
        idx_part, pt = l.split('|', 1)
        idx_str = idx_part[1:]
        if ':' in idx_str:
            idx_str = idx_str.split(':')[0]
        try:
            i = int(idx_str)
        except ValueError:
            continue
        todos[i] = pt

lotes = []
for i in sorted(todos.keys()):
    jp = None
    for l in pathlib.Path('reports/nds_sunburst/unicos.jsonl').read_text(encoding='utf-8').splitlines():
        if not l.strip():
            continue
        r = json.loads(l)
        if r['g'] == 49 and r['i'] == i:
            jp = r['jp']
            break
    lotes.append({'g': 49, 'i': i, 'jp': jp, 'pt': todos[i]})

lotes.sort(key=lambda r: r['i'])
pathlib.Path('translations/nds_sunburst/por_jp/g49.jsonl').write_text(
    '\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n',
    encoding='utf-8')
print('montado g49 com', len(lotes), 'entradas')
