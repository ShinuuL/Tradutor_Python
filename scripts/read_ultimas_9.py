import json
entries = [
    (45, 2), (45, 21), (45, 49), (45, 52),
    (46, 15), (46, 31), (46, 34), (46, 98), (46, 140),
]
for g, i in entries:
    with open('translations/nds_sunburst/ptbr.jsonl', encoding='utf-8') as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get('group') == g and r.get('index') == i:
                print('=== g%d i%d ===' % (g, i))
                print('  JP: %s' % r.get('jp', '')[:150])
                print('  PT: %s' % r.get('pt', '')[:150])
                print()
                break
