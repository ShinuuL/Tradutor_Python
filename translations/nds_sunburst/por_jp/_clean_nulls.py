import json, pathlib

def clean_nulls(path):
    lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
    fixed = 0
    out = []
    for line in lines:
        if not line.strip():
            continue
        r = json.loads(line)
        orig_pt = r['pt']
        new_pt = orig_pt.replace('\x00', '')
        # Também limpar espacos duplos
        new_pt = re.sub(r'  +', ' ', new_pt)
        if new_pt != orig_pt:
            fixed += 1
        r['pt'] = new_pt
        out.append(json.dumps(r, ensure_ascii=False))
    pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
    print('%s: %d entradas limpas de %d' % (path, fixed, len(out)))

import re
for g in [49, 50, 51]:
    path = 'translations/nds_sunburst/por_jp/g%d.jsonl' % g
    clean_nulls(path)
