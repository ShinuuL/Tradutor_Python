import json, pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g46.jsonl')
lotes = [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]

for r in lotes:
    pt = r['pt']
    # Corrigir {0xFFEED} de volta para {0xFFED}
    if '{0xFFEED}' in pt:
        r['pt'] = pt.replace('{0xFFEED}', '{0xFFED}')
        print('Corrigido i:', r.get('i', '?'))
    # Corrigir {0xFFE solto (sem o último })
    if '{0xFFE' in pt and '{0xFFEE}' not in pt:
        # Encontrar {0xFFE que não é seguido por E}
        import re
        r['pt'] = re.sub(r'\{0xFFE(?![EF])', '{0xFFEE}', pt)
        print('Corrigido {0xFFE:', r['pt'][-80:])

p.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n', encoding='utf-8')
print('feito')
