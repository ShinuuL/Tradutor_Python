import json, pathlib, re

def extract_tags(text):
    return re.findall(r'\{[^{}]+\}', text)

def remove_tags(text):
    return re.sub(r'\{[^{}]+\}', '', text)

def fix_tags_only(r):
    """Apenas sincroniza tags com JP, mantendo o texto PT."""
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
    
    # Limpar espaços nas pontas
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

def process_group(g):
    path = 'translations/nds_sunburst/ptbr.jsonl'
    lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
    fixed = 0
    out = []
    for line in lines:
        if not line.strip():
            out.append(line)
            continue
        r = json.loads(line)
        if r.get('group') == g:
            orig_pt = r.get('pt', '')
            new_pt = fix_tags_only(r)
            if new_pt != orig_pt:
                fixed += 1
            r['pt'] = new_pt
        out.append(json.dumps(r, ensure_ascii=False))
    pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
    print('g%d: %d entradas com tags corrigidas' % (g, fixed))

for g in [45, 46]:
    process_group(g)
