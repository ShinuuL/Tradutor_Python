import json, pathlib, re

p = pathlib.Path('translations/nds_sunburst/por_jp/g46.jsonl')
lotes = [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]

for r in lotes:
    pt = r['pt']
    # Encontrar { que não é seguido por BR} ou 0x
    for m in re.finditer(r'\{', pt):
        pos = m.start()
        resto = pt[pos:pos+5]
        if not resto.startswith('{BR}') and not resto.startswith('{0x'):
            print('i:', r.get('i', '?'), 'pos:', pos, 'contexto:', repr(pt[max(0,pos-10):pos+15]))
