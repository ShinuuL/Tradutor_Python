import json, pathlib, re

def count_br_lines(text):
    return len([p for p in text.split('{BR}') if p.strip()])

def break_long_line(text, max_chars=30):
    """Quebra uma linha longa em palavras, tentando não exceder max_chars por linha."""
    if len(text) <= max_chars:
        return [text]
    
    palavras = text.split()
    linhas = []
    linha_atual = ''
    
    for palavra in palavras:
        teste = (linha_atual + ' ' + palavra).strip() if linha_atual else palavra
        if len(teste) <= max_chars or not linha_atual:
            linha_atual = teste
        else:
            linhas.append(linha_atual)
            linha_atual = palavra
    
    if linha_atual:
        linhas.append(linha_atual)
    
    return linhas

def fix_long_lines(r):
    """Tenta quebrar linhas longas sem exceder o número de linhas do JP."""
    jp = r['jp']
    pt = r['pt']
    if not pt:
        return pt
    
    jp_lines = count_br_lines(jp)
    partes = pt.split('{BR}')
    partes = [p.strip() for p in partes if p.strip()]
    
    novas_partes = []
    for parte in partes:
        if len(parte) <= 30:
            novas_partes.append(parte)
        else:
            # Tentar quebrar em linhas menores
            linhas_quebradas = break_long_line(parte, 30)
            novas_partes.extend(linhas_quebradas)
    
    # Verificar se não excede o número de linhas do JP
    if len(novas_partes) > jp_lines:
        return pt  # Não pode quebrar, retornar original
    
    return '{BR}'.join(novas_partes)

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
    g = r.get('group')
    if g in [45, 46]:
        orig_pt = r.get('pt', '')
        new_pt = fix_long_lines(r)
        if new_pt != orig_pt:
            fixed += 1
            r['pt'] = new_pt
        else:
            unchanged += 1
    out.append(json.dumps(r, ensure_ascii=False))

pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
print('Linhas longas quebradas: %d' % fixed)
print('Inalteradas: %d' % unchanged)
