import json, pathlib, re

def count_br_lines(text):
    return len([p for p in text.split('{BR}') if p.strip()])

def extract_tags(text):
    return re.findall(r'\{[^{}]+\}', text)

def remove_tags(text):
    return re.sub(r'\{[^{}]+\}', '', text)

MAX_CHARS_PER_LINE = 28  # ~192px / 6.8px por caractere ~= 28, margem de segurança

def shorten_line(text, max_chars):
    """Encurta uma linha removendo palavras desnecessárias."""
    if len(text) <= max_chars:
        return text
    # Remover tags para calcular
    texto_sem_tags = remove_tags(text)
    if len(texto_sem_tags) <= max_chars:
        return text
    # Tentar encurtar removendo advérbios e conectivos
    palavras = texto_sem_tags.split()
    if len(palavras) <= 1:
        # Uma palavra muito longa, truncar
        return texto_sem_tags[:max_chars-3] + '...'
    # Manter apenas as primeiras palavras
    resultado = ''
    for p in palavras:
        if len(resultado) + len(p) + 1 <= max_chars:
            resultado = (resultado + ' ' + p).strip()
        else:
            break
    return resultado

def fix_long_line(r):
    """Corrige linha longa sem criar linhas demais."""
    jp = r['jp']
    pt = r['pt']
    if not pt:
        return pt
    
    jp_lines = count_br_lines(jp)
    jp_tags = extract_tags(jp)
    
    # Remover tags do PT
    pt_text = remove_tags(pt)
    partes_pt = [p.strip() for p in pt_text.split('{BR}') if p.strip()]
    
    # Se há mais linhas no PT que no JP, mesclar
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
    
    # Agora tentar encurtar cada linha que está muito longa
    novas_partes = []
    for parte in partes_pt:
        if len(parte) <= MAX_CHARS_PER_LINE:
            novas_partes.append(parte)
        else:
            # Tentar encurtar
            encurtada = shorten_line(parte, MAX_CHARS_PER_LINE)
            novas_partes.append(encurtada)
    
    # Reconstruir com tags do JP
    result_parts = []
    text_idx = 0
    for tag in jp_tags:
        result_parts.append(tag)
        if text_idx < len(novas_partes):
            result_parts.append(novas_partes[text_idx])
            text_idx += 1
    while text_idx < len(novas_partes):
        result_parts.append(novas_partes[text_idx])
        text_idx += 1
    
    pt = ''.join(result_parts)
    
    # Limpar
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
out = []
for line in lines:
    if not line.strip():
        out.append(line)
        continue
    r = json.loads(line)
    g = r.get('group')
    if g in [39, 40, 45, 46]:
        orig_pt = r.get('pt', '')
        new_pt = fix_long_line(r)
        if new_pt != orig_pt:
            fixed += 1
            r['pt'] = new_pt
    out.append(json.dumps(r, ensure_ascii=False))

pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
print('Entradas corrigidas (linhas longas): %d' % fixed)
