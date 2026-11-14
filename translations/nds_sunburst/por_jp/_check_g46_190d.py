import json, pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g46.jsonl')
lotes = [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]

for r in lotes:
    pt = r['pt']
    if '{' in pt and '{BR}' not in pt and '{0x' not in pt:
        print('Linha com { solto:', pt[:200])

# Mostrar todas as linhas com {
for r in lotes:
    pt = r['pt']
    if '{' in pt:
        # Verificar se há { não seguido por BR} ou 0x
        import re
        for m in re.finditer(r'\{', pt):
            resto = pt[m.start():m.start()+5]
            if not (resto.startswith('{BR}') or resto.startswith('{0x')):
                print('PROBLEMA:', r['pt'][:200])
                print('Contexto do {:', repr(pt[m.start():m.start()+20]))
