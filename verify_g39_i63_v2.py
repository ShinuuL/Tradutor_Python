import json
with open('translations/nds_sunburst/ptbr.jsonl', encoding='utf-8') as f:
    for line in f:
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get('group') == 39 and r.get('index') == 63:
            print('g39 i63 PT:', r.get('pt', '')[:120])
            break
