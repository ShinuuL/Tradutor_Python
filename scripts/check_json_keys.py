import json
with open('translations/nds_sunburst/ptbr.jsonl', encoding='utf-8') as f:
    for i, line in enumerate(f):
        if not line.strip():
            continue
        r = json.loads(line)
        if i < 3:
            print('Chaves:', list(r.keys()))
        if r.get('group') == 39 and r.get('index') == 63:
            print('g39 i63 encontrado com group/index')
            break
        if r.get('g') == 39 and r.get('i') == 63:
            print('g39 i63 encontrado com g/i')
            break
