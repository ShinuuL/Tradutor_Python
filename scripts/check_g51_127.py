import json
path = 'translations/nds_sunburst/por_jp/g51.jsonl'
with open(path, encoding='utf-8') as f:
    for line in f:
        if not line.strip():
            continue
        r = json.loads(line)
        if r['i'] == 127:
            print('g51 i%d: JP=%s' % (r['i'], r['jp'][:80]))
            print('       PT=%s' % r['pt'][:100])
            print()
