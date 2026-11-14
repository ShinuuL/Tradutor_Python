import json, pathlib, re

def count_br_lines(text):
    partes = text.split('{BR}')
    return len([p for p in partes if p.strip()])

def fix_remaining(pt, jp):
    """Correcao final para erros restantes: linhas longas, linhas vazias, linhas demais."""
    if not pt:
        return pt
    
    jp_lines = count_br_lines(jp)
    pt_lines = count_br_lines(pt)
    
    # 1. Remover linhas vazias
    partes = pt.split('{BR}')
    partes = [p for p in partes if p.strip()]
    
    # 2. Se ainda tem mais linhas que JP, mesclar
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
    
    # 3. Para linhas ainda longas, quebrar em espacos (se isso nao criar linhas demais)
    # Estimativa: ~6 chars por 192px -> ~32 chars por linha segura
    novas_partes = []
    for parte in partes:
        parte = parte.strip()
        if not parte:
            continue
        if len(parte) <= 30:
            novas_partes.append(parte)
        else:
            # Tentar quebrar em espacos sem exceder jp_lines
            palavras = parte.split()
            linha_atual = ''
            for palavra in palavras:
                teste = (linha_atual + ' ' + palavra).strip()
                if len(teste) <= 30 or not linha_atual:
                    linha_atual = teste
                else:
                    novas_partes.append(linha_atual)
                    linha_atual = palavra
            if linha_atual:
                novas_partes.append(linha_atual)
    
    # Se quebra create linhas demais, desfazer a quebra e manter a linha longa
    if len(novas_partes) > jp_lines:
        # Reconstruir sem quebra, apenas juntando com espacos
        novas_partes = [' '.join(p.split()) for p in partes]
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
    
    result = '{BR}'.join(novas_partes)
    
    # Limpeza final
    while result.startswith('{BR}'):
        result = result[4:]
    while result.endswith('{BR}'):
        result = result[:-4]
    
    return result

def process_file(path):
    lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
    fixed = 0
    out = []
    for line in lines:
        if not line.strip():
            continue
        r = json.loads(line)
        orig_pt = r['pt']
        new_pt = fix_remaining(orig_pt, r['jp'])
        if new_pt != orig_pt:
            fixed += 1
        r['pt'] = new_pt
        out.append(json.dumps(r, ensure_ascii=False))
    
    pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
    print('%s: %d entradas corrigidas de %d' % (path, fixed, len(out)))

for g in [49, 50, 51]:
    path = 'translations/nds_sunburst/por_jp/g%d.jsonl' % g
    process_file(path)
