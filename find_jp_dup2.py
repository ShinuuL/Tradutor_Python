import json, pathlib
for path in sorted(pathlib.Path('translations/nds_sunburst/por_jp').glob('*.jsonl')):
    with open(path, encoding='utf-8') as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            jp = r.get('jp', '')
            if jp.startswith('これで ほんじつの'):
                print('%s: g=%s i=%s' % (path.name, r.get('g','?'), r.get('i','?')))
                print('  JP: %s' % jp[:100])
                print('  PT: %s' % r.get('pt','')[:100])
                print()
