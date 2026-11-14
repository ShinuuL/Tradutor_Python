import json, pathlib, re

def fix_pt(pt):
    if not pt:
        return pt
    
    # Protege tags ja corretas
    pt = pt.replace('{BR}', '\x00BR\x00')
    pt = pt.replace('{0xFFED}', '\x00FFED\x00')
    pt = pt.replace('{0xFFEE}', '\x00FFEE\x00')
    pt = pt.replace('{0xFFEA}', '\x00FFEA\x00')
    pt = pt.replace('{0x00FB}', '\x0000FB\x00')
    
    # Corrige {BR" / {BR> / {BR)
    pt = re.sub(r'\{BR[">)]', '{BR}', pt)
    
    # Corrige BRO / BRo (era {BR}O com letra colada) - BR + o/O como palavra separada
    pt = re.sub(r'(?<![a-zA-Z])BR[oO](?![a-zA-Z])', lambda m: '{BR}' + m.group(0)[2], pt)
    
    # Corrige BR e br nu como token independente (nao dentro de outras palavras)
    # Lookbehind/lookahead que nao seja letra
    pt = re.sub(r'(?<![a-zA-Z])BR(?![a-zA-Z])', '{BR}', pt)
    pt = re.sub(r'(?<![a-zA-Z])br(?![a-zA-Z])', '{BR}', pt)
    
    # Corrige 0x tags nuas
    pt = re.sub(r'(?<!\{)0xFFED(?!\})', '{0xFFED}', pt)
    pt = re.sub(r'(?<!\{)0xFFEE(?!\})', '{0xFFEE}', pt)
    pt = re.sub(r'(?<!\{)0xFFEA(?!\})', '{0xFFEA}', pt)
    pt = re.sub(r'(?<!\{)0x00FB(?!\})', '{0x00FB}', pt)
    
    # Restaura tags protegidas
    pt = pt.replace('\x00BR\x00', '{BR}')
    pt = pt.replace('\x00FFED\x00', '{0xFFED}')
    pt = pt.replace('\x00FFEE\x00', '{0xFFEE}')
    pt = pt.replace('\x00FFEA\x00', '{0xFFEA}')
    pt = pt.replace('\x0000FB\x00', '{0x00FB}')
    
    # Remove espacos sobrando nas pontas de cada linha
    linhas = pt.split('{BR}')
    linhas = [l.strip() for l in linhas]
    pt = '{BR}'.join(linhas)
    
    # Remove linhas vazias duplicadas
    while '{BR}{BR}' in pt:
        pt = pt.replace('{BR}{BR}', '{BR}')
    
    # Remove {BR} no inicio ou fim
    while pt.startswith('{BR}'):
        pt = pt[4:]
    while pt.endswith('{BR}'):
        pt = pt[:-4]
    
    return pt

def process_file(path):
    lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
    fixed = 0
    out = []
    for line in lines:
        if not line.strip():
            continue
        r = json.loads(line)
        orig_pt = r['pt']
        new_pt = fix_pt(orig_pt)
        if new_pt != orig_pt:
            fixed += 1
        r['pt'] = new_pt
        out.append(json.dumps(r, ensure_ascii=False))
    
    pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
    print('%s: %d entradas corrigidas de %d' % (path, fixed, len(out)))

for g in [49, 50, 51]:
    path = 'translations/nds_sunburst/por_jp/g%d.jsonl' % g
    process_file(path)
