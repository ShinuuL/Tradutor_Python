import json, re

def count_br_lines(text):
    partes = text.split('{BR}')
    return len([p for p in partes if p.strip()])

def extract_tags(text):
    return re.findall(r'\{[^{}]+\}', text)

def check_entry(r):
    """Verifica se uma entrada tem erros de formatação."""
    jp = r['jp']
    pt = r['pt']
    errors = []
    
    # Check linhas demais
    jp_lines = count_br_lines(jp)
    pt_lines = count_br_lines(pt)
    if pt_lines > jp_lines:
        errors.append('linhas demais: %d > %d' % (pt_lines, jp_lines))
    
    # Check linha vazia
    partes = [p.strip() for p in pt.split('{BR}')]
    for i, p in enumerate(partes):
        if not p:
            errors.append('linha %d vazia' % (i+1))
    
    # Check tags diferentes
    jp_tags = extract_tags(jp)
    pt_tags = extract_tags(pt)
    if jp_tags != pt_tags:
        errors.append('tags diferentes: JP=%s PT=%s' % (jp_tags, pt_tags))
    
    # Check linha longa (estimar por comprimento)
    # ~6 chars per 192px -> ~32 chars max
    for i, p in enumerate(partes):
        if p and len(p) > 30:
            errors.append('linha %d longa (%d chars): %s' % (i+1, len(p), p[:60]))
    
    return errors

for g in [49, 50, 51]:
    path = 'translations/nds_sunburst/por_jp/g%d.jsonl' % g
    with open(path, encoding='utf-8') as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            errors = check_entry(r)
            if errors:
                print('=== g%d i%d ===' % (g, r['i']))
                for e in errors:
                    print('  %s' % e)
                print('  JP: %s' % r['jp'][:100])
                print('  PT: %s' % r['pt'][:100])
                print()
