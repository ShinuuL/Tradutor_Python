import json, pathlib, re

def count_br_lines(text):
    partes = text.split('{BR}')
    return len([p for p in partes if p.strip()])

def merge_lines_to_match(pt, jp):
    """Mescla linhas PT para nao exceder a contagem de linhas do JP."""
    jp_lines = count_br_lines(jp)
    pt_lines = count_br_lines(pt)
    if pt_lines <= jp_lines:
        return pt
    
    partes = [p.strip() for p in pt.split('{BR}') if p.strip()]
    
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

def process_file(path):
    lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
    fixed = 0
    out = []
    for line in lines:
        if not line.strip():
            continue
        r = json.loads(line)
        orig_pt = r['pt']
        new_pt = merge_lines_to_match(orig_pt, r['jp'])
        if new_pt != orig_pt:
            fixed += 1
        r['pt'] = new_pt
        out.append(json.dumps(r, ensure_ascii=False))
    
    pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
    print('%s: %d entradas mescladas de %d' % (path, fixed, len(out)))

for g in [49, 50, 51]:
    path = 'translations/nds_sunburst/por_jp/g%d.jsonl' % g
    process_file(path)
