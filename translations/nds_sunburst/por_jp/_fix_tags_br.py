import json, pathlib, re

def fix_pt(pt):
    """Corrige tags malformadas no texto PT."""
    if not pt:
        return pt
    
    # Protege tags ja corretas
    pt = pt.replace('{BR}', '\x00BR\x00')
    pt = pt.replace('{0xFFED}', '\x00FFED\x00')
    pt = pt.replace('{0xFFEE}', '\x00FFEE\x00')
    pt = pt.replace('{0xFFEA}', '\x00FFEA\x00')
    pt = pt.replace('{0x00FB}', '\x0000FB\x00')
    pt = pt.replace('{0xFFF0}', '\x00FFF0\x00')
    pt = pt.replace('{0xFFF1}', '\x00FFF1\x00')
    pt = pt.replace('{0xFFF2}', '\x00FFF2\x00')
    pt = pt.replace('{0xFFE9}', '\x00FFE9\x00')
    
    # Corrige {BR" / {BR> / {BR) / {BR} variants malformados
    pt = re.sub(r'\{BR[">)]', '{BR}', pt)
    
    # Corrige br minusculo
    pt = re.sub(r'(?<!\{)br(?!\})', '{BR}', pt)
    
    # Corrige BRO (era {BR}O com O colado)
    pt = re.sub(r'(?<!\{)BR(?=O)', '{BR}', pt)
    
    # Corrige BR nu (nao dentro de chaves)
    pt = re.sub(r'(?<!\{)BR(?!\})', '{BR}', pt)
    
    # Corrige 0x tags nuas
    pt = re.sub(r'(?<!\{)0xFFED(?!\})', '{0xFFED}', pt)
    pt = re.sub(r'(?<!\{)0xFFEE(?!\})', '{0xFFEE}', pt)
    pt = re.sub(r'(?<!\{)0xFFEA(?!\})', '{0xFFEA}', pt)
    pt = re.sub(r'(?<!\{)0x00FB(?!\})', '{0x00FB}', pt)
    pt = re.sub(r'(?<!\{)0xFFF0(?!\})', '{0xFFF0}', pt)
    pt = re.sub(r'(?<!\{)0xFFF1(?!\})', '{0xFFF1}', pt)
    pt = re.sub(r'(?<!\{)0xFFF2(?!\})', '{0xFFF2}', pt)
    pt = re.sub(r'(?<!\{)0xFFE9(?!\})', '{0xFFE9}', pt)
    
    # Restaura tags protegidas
    pt = pt.replace('\x00BR\x00', '{BR}')
    pt = pt.replace('\x00FFED\x00', '{0xFFED}')
    pt = pt.replace('\x00FFEE\x00', '{0xFFEE}')
    pt = pt.replace('\x00FFEA\x00', '{0xFFEA}')
    pt = pt.replace('\x0000FB\x00', '{0x00FB}')
    pt = pt.replace('\x00FFF0\x00', '{0xFFF0}')
    pt = pt.replace('\x00FFF1\x00', '{0xFFF1}')
    pt = pt.replace('\x00FFF2\x00', '{0xFFF2}')
    pt = pt.replace('\x00FFE9\x00', '{0xFFE9}')
    
    # Remove espacos sobrando nas pontas de cada linha
    linhas = pt.split('{BR}')
    linhas = [l.strip() for l in linhas]
    pt = '{BR}'.join(linhas)
    
    # Remove linhas vazias entre {BR}
    while '{BR}{BR}' in pt:
        pt = pt.replace('{BR}{BR}', '{BR}')
    
    # Remove {BR} no inicio ou fim
    while pt.startswith('{BR}'):
        pt = pt[4:]
    while pt.endswith('{BR}'):
        pt = pt[:-4]
    
    return pt

def process_file(path):
    """Processa um arquivo jsonl, corrigindo todos os lotes."""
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
    print(f'{path}: {fixed} entradas corrigidas de {len(out)}')

for g in [49, 50, 51]:
    path = 'translations/nds_sunburst/por_jp/g%d.jsonl' % g
    process_file(path)
