import json
entries = [
    (46, 127), (46, 142), (46, 143), (46, 156),
    (46, 162), (46, 163), (46, 174), (46, 179), (46, 180), (46, 190), (46, 191),
]
for g, i in entries:
    with open('translations/nds_sunburst/ptbr.jsonl', encoding='utf-8') as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get('group') == g and r.get('index') == i:
                print('=== g%d i%d ===' % (g, i))
                print('  JP: %s' % r.get('jp', '')[:200])
                print('  PT: %s' % r.get('pt', '')[:200])
                print()
                break
