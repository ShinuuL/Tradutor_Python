import json, pathlib, re

def extract_tags(text):
    """Extrai todas as tags {xxxx} do texto em ordem."""
    return re.findall(r'\{[^{}]+\}', text)

def remove_tags(text):
    """Remove todas as tags {xxxx} do texto."""
    return re.sub(r'\{[^{}]+\}', '', text)

def sync_tags(pt, jp):
    """Sincroniza as tags do PT com as do JP (mesma sequencia, mesma ordem)."""
    jp_tags = extract_tags(jp)
    pt_text = remove_tags(pt)
    
    if not jp_tags:
        return pt_text.strip()
    
    # Reconstruir PT com as tags do JP
    # Estrategia: colocar o texto PT entre as tags do JP
    # Se houver mais tags que segmentos de texto, distribuir o texto
    text_parts = pt_text.split('{BR}')
    text_parts = [p.strip() for p in text_parts if p.strip()]
    
    if not text_parts:
        return pt
    
    # Construir resultado: tag + texto + tag + texto + ...
    # Usar as tags do JP como modelo
    result_parts = []
    text_idx = 0
    
    for tag in jp_tags:
        result_parts.append(tag)
        if text_idx < len(text_parts):
            result_parts.append(text_parts[text_idx])
            text_idx += 1
    
    # Adicionar texto restante no final
    while text_idx < len(text_parts):
        result_parts.append(text_parts[text_idx])
        text_idx += 1
    
    result = ''.join(result_parts)
    
    # Se nao tem {BR} mas o original tinha, adicionar nos lugares certos
    # (heuristica: colocar {BR} antes de tags que vem depois de muito texto)
    return result

def break_long_lines(pt, max_px=192):
    """Quebra linhas longas em espacos."""
    # Estimativa simples: ~5.3px por caractere ASCII, ~10px por caractere japones
    # Para simplificar, usar ~60 caracteres como limite aproximado para 192px
    partes = pt.split('{BR}')
    novas_partes = []
    for parte in partes:
        if len(parte) <= 32:  # ~32 chars * 6px = ~192px, margem de seguranca
            novas_partes.append(parte)
        else:
            # Quebrar em espacos
            palavras = parte.split(' ')
            linha_atual = ''
            for palavra in palavras:
                if len(linha_atual) + len(palavra) + 1 <= 32:
                    if linha_atual:
                        linha_atual += ' ' + palavra
                    else:
                        linha_atual = palavra
                else:
                    if linha_atual:
                        novas_partes.append(linha_atual)
                    linha_atual = palavra
            if linha_atual:
                novas_partes.append(linha_atual)
    
    return '{BR}'.join(novas_partes)

def fix_all_v2(pt, jp):
    """Correcao abrangente v2."""
    if not pt:
        return pt
    
    # 1. Sincronizar tags com JP
    new_pt = sync_tags(pt, jp)
    
    # 2. Quebrar linhas longas (heuristica)
    # Só quebrar se o check reportaria "larga demais"
    # Para nao causar "linhas demais", ser conservador
    new_pt = break_long_lines(new_pt)
    
    # 3. Limpar espacos e linhas vazias
    partes = new_pt.split('{BR}')
    partes = [p.strip() for p in partes if p.strip()]
    new_pt = '{BR}'.join(partes)
    
    # Remover {BR} no inicio/fim
    while new_pt.startswith('{BR}'):
        new_pt = new_pt[4:]
    while new_pt.endswith('{BR}'):
        new_pt = new_pt[:-4]
    
    return new_pt

def process_file(path):
    lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
    fixed = 0
    out = []
    for line in lines:
        if not line.strip():
            continue
        r = json.loads(line)
        orig_pt = r['pt']
        new_pt = fix_all_v2(orig_pt, r['jp'])
        if new_pt != orig_pt:
            fixed += 1
        r['pt'] = new_pt
        out.append(json.dumps(r, ensure_ascii=False))
    
    pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
    print('%s: %d entradas corrigidas de %d' % (path, fixed, len(out)))

for g in [49, 50, 51]:
    path = 'translations/nds_sunburst/por_jp/g%d.jsonl' % g
    process_file(path)
