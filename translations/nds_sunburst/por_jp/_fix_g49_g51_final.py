import json, pathlib

for g in [49, 51]:
    p = pathlib.Path(f'translations/nds_sunburst/por_jp/g{g}.jsonl')
    if not p.exists():
        print(f'g{g}.jsonl não existe')
        continue
    
    lotes = []
    for line in p.read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
            pt = r['pt']
            pt = pt.replace('|', '').replace('>', '').replace('{', '').replace('}', '')
            pt = pt.replace('的', '其').replace('～', '〜')
            r['pt'] = pt
            lotes.append(r)
        except json.JSONDecodeError:
            print(f"Erro ao ler linha em g{g}: {line[:50]}")
    
    p.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n', encoding='utf-8')
    print(f'g{g}: {len(lotes)} entradas')

print('feito')
