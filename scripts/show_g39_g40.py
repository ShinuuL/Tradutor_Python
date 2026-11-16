import json
for g, i in [(39, 63), (39, 173), (39, 174), (40, 27), (40, 68), (40, 115)]:
    path = 'translations/nds_sunburst/por_jp/g%d.jsonl' % g
    with open(path, encoding='utf-8') as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            if r['g'] == g and r['i'] == i:
                print('=== g%d i%d ===' % (g, i))
                print('  JP: %s' % r['jp'][:120])
                print('  PT: %s' % r['pt'][:120])
                print()
                break
