import json, pathlib, re

# Entradas com erro de tags diferentes (do check output v28)
tag_error_entries = {
    (45, 72), (45, 74), (45, 75), (45, 78), (45, 80), (45, 91),
    (45, 103), (45, 104), (45, 105), (45, 108), (45, 112), (45, 141),
    (45, 145), (45, 158), (45, 166),
    (46, 3), (46, 12), (46, 13), (46, 30), (46, 31), (46, 32),
    (46, 34), (46, 38), (46, 51), (46, 61), (46, 69), (46, 71),
    (46, 91), (46, 93), (46, 96), (46, 101), (46, 104), (46, 105),
    (46, 111), (46, 125), (46, 141), (46, 170),
}

def extract_tags(text):
    return re.findall(r'\{[^{}]+\}', text)

def remove_tags(text):
    return re.sub(r'\{[^{}]+\}', '', text)

def fix_tags_selective(r):
    """Sincroniza tags apenas quando possível (remove tags extras, mantém ordem do JP)."""
    jp = r['jp']
    pt = r['pt']
    if not pt:
        return pt
    
    jp_tags = extract_tags(jp)
    pt_text = remove_tags(pt)
    partes_pt = [p.strip() for p in pt_text.split('{BR}') if p.strip()]
    
    result_parts = []
    text_idx = 0
    for tag in jp_tags:
        result_parts.append(tag)
        if text_idx < len(partes_pt):
            result_parts.append(partes_pt[text_idx])
            text_idx += 1
    while text_idx < len(partes_pt):
        result_parts.append(partes_pt[text_idx])
        text_idx += 1
    
    pt = ''.join(result_parts)
    
    partes = pt.split('{BR}')
    partes = [p.strip() for p in partes]
    pt = '{BR}'.join(partes)
    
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
unchanged = 0
out = []
for line in lines:
    if not line.strip():
        out.append(line)
        continue
    r = json.loads(line)
    key = (r.get('group'), r.get('index'))
    if key in tag_error_entries:
        orig_pt = r.get('pt', '')
        new_pt = fix_tags_selective(r)
        if new_pt != orig_pt:
            fixed += 1
            r['pt'] = new_pt
        else:
            unchanged += 1
    out.append(json.dumps(r, ensure_ascii=False))

pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
print('Entradas com tags alteradas: %d' % fixed)
print('Entradas sem alteração: %d' % unchanged)
print('Total processadas: %d' % len(tag_error_entries))
