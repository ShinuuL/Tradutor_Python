import json
path = 'translations/nds_sunburst/por_jp/g51.jsonl'
with open(path, encoding='utf-8') as f:
    for line in f:
        if not line.strip():
            continue
        r = json.loads(line)
        if r['i'] in [85, 111, 127]:
            print('g51 i%d: JP=%s' % (r['i'], r['jp'][:60]))
            print('       PT=%s' % r['pt'][:80])
            print()
