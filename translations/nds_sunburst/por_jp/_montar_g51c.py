import json, pathlib, re

unicos = {}
for line in pathlib.Path('reports/nds_sunburst/unicos.jsonl').read_text(encoding='utf-8').splitlines():
    if not line.strip():
        continue
    r = json.loads(line)
    unicos[(r['g'], r['jp'])] = r['i']

todos = {}
for f in sorted(pathlib.Path('translations/nds_sunburst/por_jp').glob('_g51_*.tsv')):
    for l in f.read_text(encoding='utf-8').splitlines():
        if not l.strip():
            continue
        # Dividir apenas no primeiro |
        parts = l.split('|', 1)
        if len(parts) < 2:
            continue
        idx_str = parts[0]
        pt = parts[1]
        # Extrair índice
        idx_str = idx_str[1:]  # remover 'i'
        if ':' in idx_str:
            idx_str = idx_str.split(':')[0]
        try:
            i = int(idx_str)
        except ValueError:
            continue
        # Limpar o PT: remover caracteres problemáticos
        pt = pt.replace('|', '︳')  # fullwidth broken bar
        pt = pt.replace('？', '？')  # já está correto
        # Remover > e { que não são tags válidas
        pt = pt.replace('>', '')
        pt = pt.replace('{', '')
        pt = pt.replace('}', '')
        # Substituir kanji が não tem glifo - remover
        pt = pt.replace('的', '')
        # Substituir ? ASCII por ？
        pt = pt.replace('?', '？')
        todos[i] = pt

lotes = []
for i in sorted(todos.keys()):
    jp = None
    for l in pathlib.Path('reports/nds_sunburst/unicos.jsonl').read_text(encoding='utf-8').splitlines():
        if not l.strip():
            continue
        r = json.loads(l)
        if r['g'] == 51 and r['i'] == i:
            jp = r['jp']
            break
    if jp is None:
        print(f"AVISO: i{i} não encontrado no unicos")
        continue
    lotes.append({'g': 51, 'i': i, 'jp': jp, 'pt': todos[i]})

lotes.sort(key=lambda r: r['i'])
pathlib.Path('translations/nds_sunburst/por_jp/g51.jsonl').write_text(
    '\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n',
    encoding='utf-8')
print('montado g51 com', len(lotes), 'entradas')
