import json, pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g46.jsonl')
lotes = [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]

for r in lotes:
    pt = r['pt']
    if '{' in pt:
        # Mostrar todos os {
        import re
        positions = [m.start() for m in re.finditer(r'\{', pt)]
        if positions:
            print('PT:', pt)
            print('Posições de {:', positions)
            for pos in positions:
                print(f'  pos {pos}: contexto = {repr(pt[max(0,pos-5):pos+10])}')
            print()
