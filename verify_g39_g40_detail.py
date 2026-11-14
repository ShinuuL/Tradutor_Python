import json
with open('translations/nds_sunburst/ptbr.jsonl', encoding='utf-8') as f:
    for line in f:
        if not line.strip():
            continue
        r = json.loads(line)
        g = r.get('group')
        i = r.get('index')
        if g in [39, 40] and i in [63, 173, 174, 27, 68, 115]:
            pt = r.get('pt', '')
            jp = r.get('jp', '')
            print('=== g%d i%d ===' % (g, i))
            print('  JP linhas:', jp.count('{BR}') + 1)
            print('  PT linhas:', pt.count('{BR}') + 1)
            print('  JP tags:', [t for t in __import__('re').findall(r'\{[^{}]+\}', jp)])
            print('  PT tags:', [t for t in __import__('re').findall(r'\{[^{}]+\}', pt)])
            print('  PT: %s' % pt[:120])
            print()
