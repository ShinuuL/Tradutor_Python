import json, pathlib, re

def count_br(text):
    return text.count('{BR}')

def fix_lines_demais(pt, jp):
    """Mescla linhas PT para nao exceder a contagem de linhas do JP."""
    jp_lines = count_br(jp) + 1
    pt_lines = count_br(pt) + 1
    if pt_lines <= jp_lines:
        return pt
    
    partes = pt.split('{BR}')
    # Mesclar partes adjacentes ate atingir jp_lines
    while len(partes) > jp_lines:
        # Mesclar as duas partes mais curtas adjacentes
        best_i = 0
        best_len = len(partes[0]) + len(partes[1]) + 1
        for i in range(len(partes) - 1):
            l = len(partes[i]) + len(partes[i+1]) + 1
            if l < best_len:
                best_len = l
                best_i = i
        partes[best_i] = partes[best_i] + ' ' + partes[best_i + 1]
        del partes[best_i + 1]
    
    return '{BR}'.join(partes)

def fix_tags(pt, jp):
    """Adiciona tags {0xFFEE} faltantes com base no JP."""
    # Contar pares {0xFFEE} no JP
    jp_pairs = jp.count('{0xFFEE}') // 2
    pt_pairs = pt.count('{0xFFEE}') // 2
    if jp_pairs > pt_pairs:
        # Adicionar par faltante no inicio e fim da primeira linha
        primeira_linha = pt.split('{BR}')[0] if '{BR}' in pt else pt
        if primeira_linha and not primeira_linha.startswith('{0xFFEE}'):
            pt = pt.replace(primeira_linha, '{0xFFEE}' + primeira_linha + '{0xFFEE}', 1)
    return pt

def fix_empty_lines(pt):
    """Remove linhas vazias entre {BR}."""
    while '{BR}{BR}' in pt:
        pt = pt.replace('{BR}{BR}', '{BR}')
    while pt.startswith('{BR}'):
        pt = pt[4:]
    while pt.endswith('{BR}'):
        pt = pt[:-4]
    return pt

def process_file(path):
    lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
    fixed_lines = 0
    fixed_tags = 0
    fixed_empty = 0
    out = []
    for line in lines:
        if not line.strip():
            continue
        r = json.loads(line)
        orig_pt = r['pt']
        new_pt = orig_pt
        
        # 1. Fix linhas demais
        new_pt = fix_lines_demais(new_pt, r['jp'])
        if new_pt != orig_pt:
            fixed_lines += 1
        
        # 2. Fix tags diferentes (tentativa heurística)
        new_pt = fix_tags(new_pt, r['jp'])
        if new_pt != orig_pt:
            fixed_tags += 1
        
        # 3. Fix linhas vazias
        new_pt = fix_empty_lines(new_pt)
        if new_pt != orig_pt:
            fixed_empty += 1
        
        r['pt'] = new_pt
        out.append(json.dumps(r, ensure_ascii=False))
    
    pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
    print('%s: linhas=%d tags=%d vazias=%d de %d' % (path, fixed_lines, fixed_tags, fixed_empty, len(out)))

for g in [49, 50, 51]:
    path = 'translations/nds_sunburst/por_jp/g%d.jsonl' % g
    process_file(path)
