import json
for g, i in [(51, 85), (51, 111), (51, 127), (51, 163)]:
    path = 'translations/nds_sunburst/por_jp/g%d.jsonl' % g
    found = False
    with open(path, encoding='utf-8') as f:
        for line in f:
            r = json.loads(line)
            if r['g'] == g and r['i'] == i:
                print('g%d i%d encontrado: %s' % (g, i, r['pt'][:80]))
                found = True
                break
    if not found:
        print('g%d i%d: NAO ENCONTRADO no arquivo' % (g, i))
