import json

entries_to_fix = [
    (49, 28), (49, 43), (49, 51), (49, 79), (49, 158), (49, 168),
    (49, 174), (49, 175), (49, 176),
    (50, 181),
    (51, 85), (51, 111), (51, 127), (51, 130), (51, 161), (51, 163),
]

for g, i in entries_to_fix:
    path = 'translations/nds_sunburst/por_jp/g%d.jsonl' % g
    with open(path, encoding='utf-8') as f:
        for line in f:
            r = json.loads(line)
            if r['g'] == g and r['i'] == i:
                print('=== g%d i%d ===' % (g, i))
                print('  JP: %s' % r['jp'][:120])
                print('  PT: %s' % r['pt'][:120])
                print()
                break
