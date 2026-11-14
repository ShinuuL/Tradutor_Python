import json, pathlib, re

def count_br_lines(text):
    return len([p for p in text.split('{BR}') if p.strip()])

def break_line_aggressive(text, max_chars=22):
    """Quebra uma linha em partes pequenas."""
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

def fix_long_lines_aggressive(r):
    """Tenta quebrar linhas longas de forma mais agressiva."""
    jp = r['jp']
    pt = r['pt']
    if not pt:
        return pt
    
    jp_lines = count_br_lines(jp)
    partes = pt.split('{BR}')
    partes = [p.strip() for p in partes if p.strip()]
    
    novas_partes = []
    for parte in partes:
        if len(parte) <= 22:
            novas_partes.append(parte)
        else:
            linhas_quebradas = break_line_aggressive(parte, 22)
            novas_partes.extend(linhas_quebradas)
    
    # Verificar se não excede o número de linhas do JP
    if len(novas_partes) > jp_lines:
        return pt  # Não pode quebrar, retornar original
    
    return '{BR}'.join(novas_partes)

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
        new_pt = fix_long_lines_aggressive(r)
        if new_pt != orig_pt:
            fixed += 1
            r['pt'] = new_pt
    out.append(json.dumps(r, ensure_ascii=False))

pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
print('Linhas longas quebradas (agressivo): %d' % fixed)
