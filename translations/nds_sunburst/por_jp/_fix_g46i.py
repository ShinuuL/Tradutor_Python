import json, pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g46.jsonl')
lotes = [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]

for r in lotes:
    pt = r['pt']
    if '{' in pt and '{BR}' not in pt and '{0x' not in pt:
        print('Encontrado { solto em:', r['pt'][:100])
        # Remover { solto
        r['pt'] = pt.replace('{', '')
        print('Corrigido para:', r['pt'][:100])

p.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n', encoding='utf-8')
print('feito')
