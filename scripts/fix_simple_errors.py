import json, pathlib, re

def count_br_lines(text):
    return len([p for p in text.split('{BR}') if p.strip()])

def fix_simple(r):
    """Corrige apenas erros simples: linha vazia e espaço sobrando."""
    pt = r['pt']
    if not pt:
        return pt
    
    jp = r['jp']
    jp_lines = count_br_lines(jp)
    
    # 1. Remover linhas vazias (linhas entre {BR} que estão vazias)
    partes = pt.split('{BR}')
    novas_partes = []
    for p in partes:
        p_stripped = p.strip()
        if p_stripped:
            novas_partes.append(p_stripped)
        # Se a linha está vazia, simplesmente removê-la (não adicionar nada)
    
    pt = '{BR}'.join(novas_partes)
    
    # 2. Se após remover linhas vazias, ainda tem mais linhas que JP, mesclar
    pt_lines = count_br_lines(pt)
    if pt_lines > jp_lines:
        while len(novas_partes) > jp_lines:
            best_i = 0
            best_len = len(novas_partes[0]) + len(novas_partes[1]) + 1
            for i in range(len(novas_partes) - 1):
                l = len(novas_partes[i]) + len(novas_partes[i+1]) + 1
                if l < best_len:
                    best_len = l
                    best_i = i
            novas_partes[best_i] = novas_partes[best_i] + ' ' + novas_partes[best_i + 1]
            del novas_partes[best_i + 1]
        pt = '{BR}'.join(novas_partes)
    
    # 3. Limpar espaços nas pontas
    partes = pt.split('{BR}')
    partes = [p.strip() for p in partes]
    pt = '{BR}'.join(partes)
    
    # 4. Remover {BR} no início/fim e duplos
    while pt.startswith('{BR}'):
        pt = pt[4:]
    while pt.endswith('{BR}'):
        pt = pt[:-4]
    while '{BR}{BR}' in pt:
        pt = pt.replace('{BR}{BR}', '{BR}')
    
    return pt

# Entradas com erro de linha vazia ou espaço sobrando
simple_error_entries = set()

# Vamos identificar essas entradas do check output
# Por enquanto, vamos aplicar a correção a todas as entradas de g45 e g46
path = 'translations/nds_sunburst/ptbr.jsonl'
lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
fixed = 0
out = []
for line in lines:
    if not line.strip():
        out.append(line)
        continue
    r = json.loads(line)
    g = r.get('group')
    if g in [45, 46]:
        orig_pt = r.get('pt', '')
        new_pt = fix_simple(r)
        if new_pt != orig_pt:
            fixed += 1
            r['pt'] = new_pt
    out.append(json.dumps(r, ensure_ascii=False))

pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
print('Entradas de g45/g46 com alterações simples: %d' % fixed)
