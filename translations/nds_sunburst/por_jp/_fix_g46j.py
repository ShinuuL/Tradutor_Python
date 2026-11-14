import json, pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g46.jsonl')
lotes = [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]

for r in lotes:
    pt = r['pt']
    # Encontrar { que não é seguido por BR} ou 0x
    import re
    if re.search(r'\{(?![BR}|0x])', pt):
        print('Encontrado { solto:', r['pt'][:100])
        r['pt'] = re.sub(r'\{(?![BR}|0x])', '', pt)
        print('Corrigido:', r['pt'][:100])

p.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n', encoding='utf-8')
print('feito')
