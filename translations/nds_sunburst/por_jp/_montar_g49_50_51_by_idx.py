import json, pathlib, re

# Ler todos os JP do unicos para g49, g50, g51
unicos = {}
for line in pathlib.Path('reports/nds_sunburst/unicos.jsonl').read_text(encoding='utf-8').splitlines():
    if not line.strip():
        continue
    r = json.loads(line)
    unicos[(r['g'], r['i'])] = r['jp']

for g in [49, 50, 51]:
    todos = {}
    for f in sorted(pathlib.Path('translations/nds_sunburst/por_jp').glob(f'_g{g}_*.tsv')):
        for l in f.read_text(encoding='utf-8').splitlines():
            if not l.strip() or '|' not in l:
                continue
            parts = l.split('|', 1)
            idx_str = parts[0]
            pt = parts[1]
            # Extrair índice: "i4" -> 4
            m = re.match(r'i(\d+)', idx_str)
            if not m:
                continue
            i = int(m.group(1))
            # Limpar PT
            pt = pt.replace('|', '|').replace('>','').replace('{','').replace('}','').replace('的','').replace('?','？')
            todos[i] = pt

    lotes = []
    for i in sorted(todos.keys()):
        jp = unicos.get((g, i))
        if jp is None:
            print(f"AVISO: g{g} i{i} não encontrado no unicos")
            continue
        lotes.append({'g': g, 'i': i, 'jp': jp, 'pt': todos[i]})

    lotes.sort(key=lambda r: r['i'])
    pathlib.Path(f'translations/nds_sunburst/por_jp/g{g}.jsonl').write_text(
        '\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n',
        encoding='utf-8')
    print(f'montado g{g} com {len(lotes)} entradas')
