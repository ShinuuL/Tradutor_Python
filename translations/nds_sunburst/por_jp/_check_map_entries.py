import json
for g, i in [(51, 85), (51, 111), (51, 127), (51, 163)]:
    path = 'translations/nds_sunburst/ptbr.jsonl'
    found = False
    with open(path, encoding='utf-8') as f:
        for line in f:
            r = json.loads(line)
            if r.get('group') == g and r.get('index') == i:
                print('g%d i%d encontrado no mapa: %s' % (g, i, r.get('pt', '')[:80]))
                found = True
                break
    if not found:
        print('g%d i%d: NAO ENCONTRADO no mapa' % (g, i))
