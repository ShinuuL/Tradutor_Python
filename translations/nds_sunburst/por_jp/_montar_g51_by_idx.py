import json, pathlib, re

unicos = {}
for line in pathlib.Path('reports/nds_sunburst/unicos.jsonl').read_text(encoding='utf-8').splitlines():
    if not line.strip(): continue
    r = json.loads(line)
    unicos[(r['g'], r['i'])] = r['jp']

todos = {}
for f in sorted(pathlib.Path('translations/nds_sunburst/por_jp').glob('_g51_*.tsv')):
    for l in f.read_text(encoding='utf-8').splitlines():
        if not l.strip() or '|' not in l: continue
        parts = l.split('|', 1)
        idx_str = parts[0]
        pt = parts[1].replace('|', '︳').replace('>','').replace('{','').replace('}','').replace('的','').replace('?','？')
        # Extrair número do índice
        m = re.match(r'i(\d+)', idx_str)
        if not m:
            print(f"SKIP: idx_str='{idx_str}'")
            continue
        i = int(m.group(1))
        todos[i] = pt

lotes = []
for i in sorted(todos.keys()):
    jp = unicos.get((51, i))
    if jp is None:
        print(f"AVISO: g51 i{i} não encontrado")
        continue
    lotes.append({'g': 51, 'i': i, 'jp': jp, 'pt': todos[i]})

lotes.sort(key=lambda r: r['i'])
pathlib.Path('translations/nds_sunburst/por_jp/g51.jsonl').write_text(
    '\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n',
    encoding='utf-8')
print('montado g51 com', len(lotes), 'entradas')
