import json, pathlib

target_jp = 'これで ほんじつの エキシビジョン{BR}バトルは しゅうりょうです。{BR}みなさん さいごまで{BR}ありがとうございました。'
for path in sorted(pathlib.Path('translations/nds_sunburst/por_jp').glob('*.jsonl')):
    with open(path, encoding='utf-8') as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get('jp') == target_jp:
                print('%s: g=%s i=%s' % (path.name, r.get('g','?'), r.get('i','?')))
                print('  PT: %s' % r.get('pt','')[:100])
                print()
