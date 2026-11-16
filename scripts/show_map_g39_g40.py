import json
# Check ptbr.jsonl for g39 and g40 entries
with open('translations/nds_sunburst/ptbr.jsonl', encoding='utf-8') as f:
    for line in f:
        if not line.strip():
            continue
        r = json.loads(line)
        g = r.get('group', r.get('g'))
        i = r.get('index', r.get('i'))
        if g in [39, 40] and i in [63, 173, 174, 27, 68, 115]:
            print('=== g%d i%d ===' % (g, i))
            print('  JP: %s' % r.get('jp', '')[:120])
            print('  PT: %s' % r.get('pt', '')[:120])
            print()
