import json, pathlib, re

def count_br_lines(text):
    partes = text.split('{BR}')
    return len([p for p in partes if p.strip()])

def extract_tags(text):
    return re.findall(r'\{[^{}]+\}', text)

def remove_tags(text):
    return re.sub(r'\{[^{}]+\}', '', text)

def fix_entry(r):
    """Corrige uma entrada: tags, linhas demais, espacos, linhas longas."""
    jp = r['jp']
    pt = r['pt']
    if not pt:
        return pt
    
    # 1. Sincronizar tags com JP
    jp_tags = extract_tags(jp)
    pt_text_no_tags = remove_tags(pt)
    
    # Dividir texto PT em partes por {BR}, removendo tags antigas
    partes_pt = [p.strip() for p in pt_text_no_tags.split('{BR}') if p.strip()]
    
    # Reconstruir com tags do JP
    result_parts = []
    text_idx = 0
    for tag in jp_tags:
        result_parts.append(tag)
        if text_idx < len(partes_pt):
            result_parts.append(partes_pt[text_idx])
            text_idx += 1
    
    # Texto restante no final
    while text_idx < len(partes_pt):
        result_parts.append(partes_pt[text_idx])
        text_idx += 1
    
    pt = ''.join(result_parts)
    
    # 2. Mesclar linhas para nao exceder contagem do JP
    jp_lines = count_br_lines(jp)
    pt_lines = count_br_lines(pt)
    
    if pt_lines > jp_lines:
        partes = [p.strip() for p in pt.split('{BR}') if p.strip()]
        while len(partes) > jp_lines:
            best_i = 0
            best_len = len(partes[0]) + len(partes[1]) + 1
            for i in range(len(partes) - 1):
                l = len(partes[i]) + len(partes[i+1]) + 1
                if l < best_len:
                    best_len = l
                    best_i = i
            partes[best_i] = partes[best_i] + ' ' + partes[best_i + 1]
            del partes[best_i + 1]
        pt = '{BR}'.join(partes)
    
    # 3. Limpar espacos nas pontas de cada linha
    partes = pt.split('{BR}')
    partes = [p.strip() for p in partes]
    pt = '{BR}'.join(partes)
    
    # 4. Remover {BR} no inicio/fim
    while pt.startswith('{BR}'):
        pt = pt[4:]
    while pt.endswith('{BR}'):
        pt = pt[:-4]
    
    # 5. Remover {BR} duplos (linhas vazias)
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
            new_pt = fix_entry(r)
            if new_pt != orig_pt:
                fixed += 1
            r['pt'] = new_pt
        out.append(json.dumps(r, ensure_ascii=False))
    pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
    print('g%d: %d entradas corrigidas' % (g, fixed))

for g in [45, 46]:
    process_group(g)
