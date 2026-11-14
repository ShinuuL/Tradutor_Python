import json, pathlib, re

def count_br(text):
    return text.count('{BR}')

def fix_all(pt, jp):
    """Aplica todas as correcoes possíveis automaticamente."""
    if not pt:
        return pt
    
    jp_lines = count_br(jp) + 1
    pt_lines = count_br(pt) + 1
    
    # 1. Se PT tem mais linhas que JP, mesclar partes adjacentes
    if pt_lines > jp_lines:
        partes = pt.split('{BR}')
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
        pt = '{BR}'.join(partes)
    
    # 2. Adicionar tags {0xFFEE} faltantes
    jp_pairs = jp.count('{0xFFEE}') // 2
    pt_pairs = pt.count('{0xFFEE}') // 2
    missing_pairs = jp_pairs - pt_pairs
    if missing_pairs > 0:
        # Inserir {0xFFEE} no inicio da primeira linha e {0xFFEE} antes do ultimo {BR} ou no fim
        partes = pt.split('{BR}')
        primeira = partes[0]
        if primeira and not primeira.startswith('{0xFFEE}'):
            partes[0] = '{0xFFEE}' + primeira + '{0xFFEE}'
            pt = '{BR}'.join(partes)
            pt_pairs += 1
        # Se ainda faltam pares, adicionar na ultima linha
        if pt_pairs < jp_pairs and '{BR}' in pt:
            ultima_idx = len(partes) - 1
            ultima = partes[ultima_idx]
            if ultima and not ultima.endswith('{0xFFEE}'):
                partes[ultima_idx] = ultima + '{0xFFEE}'
                pt = '{BR}'.join(partes)
    
    # 3. Adicionar {0xFFED} se JP tem mas PT nao tem
    jp_ffed = jp.count('{0xFFED}')
    pt_ffed = pt.count('{0xFFED}')
    if jp_ffed > pt_ffed and '{0xFFED}' not in pt:
        # Adicionar no inicio
        pt = '{0xFFED}' + pt
    
    # 4. Limpar espacos e linhas vazias
    partes = pt.split('{BR}')
    partes = [p.strip() for p in partes]
    # Remover partes vazias no meio (mesclar com vizinha)
    i = 0
    while i < len(partes):
        if not partes[i]:
            if i > 0:
                partes[i-1] = partes[i-1] + ' '  # espaco onde estava o {BR}
            del partes[i]
        else:
            i += 1
    pt = '{BR}'.join(partes)
    
    # Remover {BR} no inicio/fim
    while pt.startswith('{BR}'):
        pt = pt[4:]
    while pt.endswith('{BR}'):
        pt = pt[:-4]
    
    # Remover espacos sobrando nas pontas de cada linha
    partes = pt.split('{BR}')
    partes = [p.strip() for p in partes]
    pt = '{BR}'.join(partes)
    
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
        new_pt = fix_all(orig_pt, r['jp'])
        if new_pt != orig_pt:
            fixed += 1
        r['pt'] = new_pt
        out.append(json.dumps(r, ensure_ascii=False))
    
    pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
    print('%s: %d entradas corrigidas de %d' % (path, fixed, len(out)))

for g in [49, 50, 51]:
    path = 'translations/nds_sunburst/por_jp/g%d.jsonl' % g
    process_file(path)
