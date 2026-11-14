import json

entries = [
    (49, 82), (49, 110), (49, 142), (49, 158), (49, 174), (49, 175),
    (50, 37), (50, 130), (51, 190),
]

for g, i in entries:
    path = 'translations/nds_sunburst/por_jp/g%d.jsonl' % g
    with open(path, encoding='utf-8') as f:
        for line in f:
            r = json.loads(line)
            if r['g'] == g and r['i'] == i:
                print('=== g%d i%d ===' % (g, i))
                print('  JP: %s' % r['jp'][:150])
                print('  PT: %s' % r['pt'][:150])
                print()
                break
