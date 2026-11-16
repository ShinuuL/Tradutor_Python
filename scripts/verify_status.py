import json
with open('translations/nds_sunburst/ptbr.jsonl', encoding='utf-8') as f:
    for line in f:
        if not line.strip():
            continue
        r = json.loads(line)
        g = r.get('group')
        i = r.get('index')
        if g in [39, 40] and i in [63, 173, 174, 27, 68, 115]:
            print('g%d i%d: status=%s, pt=%s' % (g, i, r.get('status'), r.get('pt', '')[:80]))
