import json, pathlib, re

def count_br_lines(text):
    return len([p for p in text.split('{BR}') if p.strip()])

def extract_tags(text):
    return re.findall(r'\{[^{}]+\}', text)

def remove_tags(text):
    return re.sub(r'\{[^{}]+\}', '', text)

def fix_all_problems(r):
    """Corrige todos os problemas de uma entrada de forma cuidadosa."""
    jp = r['jp']
    pt = r['pt']
    if not pt:
        return pt
    
    jp_lines = count_br_lines(jp)
    jp_tags = extract_tags(jp)
    
    # 1. Remover tags do PT para trabalhar apenas com texto
    pt_text = remove_tags(pt)
    partes_pt = [p.strip() for p in pt_text.split('{BR}') if p.strip()]
    
    # 2. Se há mais linhas no PT que no JP, mesclar linhas
    if len(partes_pt) > jp_lines:
        while len(partes_pt) > jp_lines:
            best_i = 0
            best_len = len(partes_pt[0]) + len(partes_pt[1]) + 1
            for i in range(len(partes_pt) - 1):
                l = len(partes_pt[i]) + len(partes_pt[i+1]) + 1
                if l < best_len:
                    best_len = l
                    best_i = i
            partes_pt[best_i] = partes_pt[best_i] + ' ' + partes_pt[best_i + 1]
            del partes_pt[best_i + 1]
    
    # 3. Reconstruir com as tags do JP na ordem correta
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
    
    # 4. Limpar espaços nas pontas de cada linha
    partes = pt.split('{BR}')
    partes = [p.strip() for p in partes]
    pt = '{BR}'.join(partes)
    
    # 5. Remover {BR} no início/fim e duplos
    while pt.startswith('{BR}'):
        pt = pt[4:]
    while pt.endswith('{BR}'):
        pt = pt[:-4]
    while '{BR}{BR}' in pt:
        pt = pt.replace('{BR}{BR}', '{BR}')
    
    return pt

# Entradas com erros (todos os grupos com erro)
error_entries = set()
# Vamos ler o check_output para identificar todas as entradas com erro
import re as re2
with open('check_output_v34.txt', encoding='utf-16', errors='replace') as f:
    for line in f:
        m = re2.match(r'g(\d+) i(\d+):', line)
        if m:
            error_entries.add((int(m.group(1)), int(m.group(2))))

print('Total de entradas com erro: %d' % len(error_entries))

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
    if key in error_entries:
        orig_pt = r.get('pt', '')
        new_pt = fix_all_problems(r)
        if new_pt != orig_pt:
            fixed += 1
            r['pt'] = new_pt
        else:
            unchanged += 1
    out.append(json.dumps(r, ensure_ascii=False))

pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
print('Entradas corrigidas: %d' % fixed)
print('Entradas inalteradas: %d' % unchanged)
