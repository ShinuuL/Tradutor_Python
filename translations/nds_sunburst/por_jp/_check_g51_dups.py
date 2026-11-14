import json
from collections import Counter
path = 'translations/nds_sunburst/por_jp/g51.jsonl'
indices = []
with open(path, encoding='utf-8') as f:
    for line in f:
        if line.strip():
            r = json.loads(line)
            indices.append(r['i'])
counts = Counter(indices)
dups = {i: c for i, c in counts.items() if c > 1}
print('Total entradas:', len(indices))
print('Indices unicos:', len(set(indices)))
print('Duplicatas:', dups)
