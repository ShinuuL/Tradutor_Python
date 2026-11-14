import json
entries = [
    (45, 53), (45, 74), (45, 78), (45, 80), (45, 91), (45, 107), (45, 108),
    (45, 136), (45, 138), (45, 141), (45, 145), (45, 158), (45, 171),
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
