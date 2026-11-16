import json
# Check g45.jsonl for these entries
target_jps = [
    'さいごの ゲストです。{BR}コグレせんしゅ。 どうぞ。。',
    'これで ほんじつのエキシビジョン{BR}バトルは しゅうりょうです。{BR}みなさん さいごまで{BR}ありがとうござい'
]
path = 'translations/nds_sunburst/por_jp/g45.jsonl'
with open(path, encoding='utf-8') as f:
    for line in f:
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get('jp') in target_jps:
            print('g45.jsonl: g=%s i=%s' % (r.get('g','?'), r.get('i','?')))
            print('  JP: %s' % r['jp'][:80])
            print('  PT: %s' % r.get('pt','')[:80])
            print()
