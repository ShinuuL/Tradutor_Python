import json

for g, i in [(49,3), (49,22), (49,0), (50,0), (50,84), (51,0), (51,85)]:
    path = 'translations/nds_sunburst/por_jp/g%d.jsonl' % g
    with open(path, encoding='utf-8') as f:
        for line in f:
            r = json.loads(line)
            if r['g'] == g and r['i'] == i:
                print('=== g%d i%d ===' % (g, i))
                print('  JP: %s' % r['jp'][:200])
                print('  PT: %s' % r['pt'][:200])
                print()
                break
