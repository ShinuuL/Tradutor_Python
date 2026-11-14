import json
with open('translations/nds_sunburst/por_jp/g49.jsonl', encoding='utf-8') as f:
    for line in f:
        r = json.loads(line)
        if r['g'] == 49 and r['i'] == 23:
            print('PT:', r['pt'])
            print('JP:', r['jp'])
            break
