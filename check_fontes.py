import json, pathlib

# Verificar se os arquivos fonte têm as entradas problemáticas
for g in [45, 46]:
    path = pathlib.Path('translations/nds_sunburst/por_jp/g%d.jsonl' % g)
    with open(path, encoding='utf-8') as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get('i') in [53, 74, 78, 80, 91, 107, 108, 136, 138, 141, 145, 158, 171] if g == 45 else r.get('i') in [3, 30, 34, 45, 51, 56, 69, 75, 79, 84, 85, 93, 94, 99, 103, 104, 105, 107, 111, 120, 124, 125, 127, 142, 143, 156, 162, 163, 174, 179, 180, 190, 191]:
                print('Fonte g%d i%d: PT=%s' % (g, r['i'], r.get('pt', '')[:100]))
