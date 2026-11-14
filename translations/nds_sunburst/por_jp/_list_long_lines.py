import json

for g in [49, 50, 51]:
    path = 'translations/nds_sunburst/por_jp/g%d.jsonl' % g
    with open(path, encoding='utf-8') as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            pt = r['pt']
            jp = r['jp']
            # Verificar se tem linha longa (>30 chars sem {BR})
            partes = [p.strip() for p in pt.split('{BR}') if p.strip()]
            for i, parte in enumerate(partes):
                if len(parte) > 30:
                    print('g%d i%d linha %d (%d chars): %s' % (g, r['i'], i+1, len(parte), parte[:100]))
                    print('   JP: %s' % jp[:100])
                    print()
