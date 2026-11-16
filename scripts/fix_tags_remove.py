import json, pathlib, re

# Entradas com erro de tags diferentes
tag_error_entries = {
    (45, 72), (45, 74), (45, 75), (45, 78), (45, 80), (45, 91),
    (45, 103), (45, 104), (45, 105), (45, 108), (45, 112), (45, 141),
    (45, 145), (45, 158), (45, 166),
    (46, 3), (46, 12), (46, 13), (46, 30), (46, 31), (46, 32),
    (46, 34), (46, 38), (46, 51), (46, 61), (46, 69), (46, 71),
    (46, 91), (46, 93), (46, 96), (46, 101), (46, 104), (46, 105),
    (46, 111), (46, 125), (46, 141), (46, 170),
}

def fix_tags_remove_extra(r):
    """Remove tags {0xFFEE} e {0xFFED} extras que causam erro."""
    jp = r['jp']
    pt = r['pt']
    if not pt:
        return pt
    
    jp_tags = set(re.findall(r'\{[^{}]+\}', jp))
    pt_tags = re.findall(r'\{[^{}]+\}', pt)
    
    # Se PT tem tags que não estão no JP, removê-las
    tags_to_remove = []
    for tag in pt_tags:
        if tag not in jp_tags and tag in ['{0xFFEE}', '{0xFFED}', '{0xFFEA}']:
            tags_to_remove.append(tag)
    
    if not tags_to_remove:
        return pt
    
    for tag in tags_to_remove:
        pt = pt.replace(tag, '', 1)  # Remover apenas uma ocorrência por vez
    
    # Limpar espaços nas pontas de cada linha
    partes = pt.split('{BR}')
    partes = [p.strip() for p in partes]
    pt = '{BR}'.join(partes)
    
    # Remover {BR} no início/fim e duplos
    while pt.startswith('{BR}'):
        pt = pt[4:]
    while pt.endswith('{BR}'):
        pt = pt[:-4]
    while '{BR}{BR}' in pt:
        pt = pt.replace('{BR}{BR}', '{BR}')
    
    return pt

path = 'translations/nds_sunburst/ptbr.jsonl'
lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
fixed = 0
out = []
for line in lines:
    if not line.strip():
        out.append(line)
        continue
    r = json.loads(line)
    key = (r.get('group'), r.get('index'))
    if key in tag_error_entries:
        orig_pt = r.get('pt', '')
        new_pt = fix_tags_remove_extra(r)
        if new_pt != orig_pt:
            fixed += 1
            r['pt'] = new_pt
    out.append(json.dumps(r, ensure_ascii=False))

pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
print('Entradas com tags removidas: %d' % fixed)
