import json
with open('reports/nds_sunburst/batches/tudo.jsonl', encoding='utf-8') as f:
    count = 0
    for line in f:
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get('group') in [39, 40] and r.get('index') in [63, 173, 174, 27, 68, 115]:
            print('g%d i%d: JP=%s' % (r['group'], r['index'], r['jp'][:60]))
            count += 1
    print('Total encontrado: %d' % count)
