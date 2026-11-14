import json
# Check g51.jsonl for entries with these JP texts
target_jps = [
    'おてやわらかに たのむよ{BR}{BR}いけ。{BR}ミラージュガオガモンBM。',
    'さいごの ゲストです。{BR}コグレせんしゅ。 どうぞ。。',
    'これで ほんじつのエキシビジョン{BR}バトルは しゅうりょうです。{BR}みなさん さいごまで{BR}ありがとうござい'
]

path = 'translations/nds_sunburst/por_jp/g51.jsonl'
with open(path, encoding='utf-8') as f:
    for line in f:
        if not line.strip():
            continue
        r = json.loads(line)
        if r['jp'] in target_jps:
            print('g51 i%d: JP=%s' % (r['i'], r['jp'][:60]))
            print('       PT=%s' % r['pt'][:80])
            print()
