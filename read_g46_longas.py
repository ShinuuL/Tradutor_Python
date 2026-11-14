import json
entries = [
    (46, 3), (46, 30), (46, 34), (46, 45), (46, 51), (46, 56),
    (46, 69), (46, 75), (46, 79), (46, 84), (46, 85), (46, 93),
    (46, 94), (46, 99), (46, 103), (46, 104), (46, 105), (46, 107),
    (46, 111), (46, 120), (46, 124), (46, 125),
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
