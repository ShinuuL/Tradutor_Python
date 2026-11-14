import json
# Check ptbr.jsonl for g51 entries i85, i111, i127
with open('translations/nds_sunburst/ptbr.jsonl', encoding='utf-8') as f:
    for line in f:
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get('group') == 51 and r.get('index') in [85, 111, 127]:
            print('mapa g51 i%d: JP=%s' % (r['index'], r.get('jp', '')[:60]))
            print('         PT=%s' % r.get('pt', '')[:80])
            print()
