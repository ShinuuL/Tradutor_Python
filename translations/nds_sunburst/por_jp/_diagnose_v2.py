import json, sys, re
sys.path.insert(0, 'src')
from tradutordgames.adapters.nds_translate import check_translation, tokenize

def check_entry_detailed(r):
    """Verifica uma entrada usando a logica do check."""
    jp = r['jp']
    pt = r['pt']
    errors = []
    
    # Tokenize both
    jp_tokens = tokenize(jp)
    pt_tokens = tokenize(pt)
    
    # Check line counts
    jp_lines = jp.count('{BR}') + 1
    pt_lines = pt.count('{BR}') + 1
    # Count non-empty lines
    jp_nonempty = len([p for p in jp.split('{BR}') if p.strip()])
    pt_nonempty = len([p for p in pt.split('{BR}') if p.strip()])
    
    if pt_nonempty > jp_nonempty:
        errors.append('linhas demais: PT=%d > JP=%d' % (pt_nonempty, jp_nonempty))
    
    # Check empty lines
    partes = pt.split('{BR}')
    for i, p in enumerate(partes):
        if not p.strip():
            errors.append('linha %d vazia' % (i+1))
    
    # Check tags
    jp_tags = re.findall(r'\{[^{}]+\}', jp)
    pt_tags = re.findall(r'\{[^{}]+\}', pt)
    if jp_tags != pt_tags:
        errors.append('tags diferentes: JP=%s PT=%s' % (jp_tags[:5], pt_tags[:5]))
    
    # Check for forbidden chars
    for ch in [';', "'", '"', '~', 'ª', 'º']:
        if ch in pt:
            errors.append('caractere proibido: %s' % ch)
    
    # Check '?' ASCII
    if '?' in pt:
        errors.append('? ASCII')
    
    return errors

for g in [49, 50, 51]:
    path = 'translations/nds_sunburst/por_jp/g%d.jsonl' % g
    with open(path, encoding='utf-8') as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            errors = check_entry_detailed(r)
            if errors:
                print('=== g%d i%d ===' % (g, r['i']))
                for e in errors:
                    print('  %s' % e)
                print('  JP: %s' % r['jp'][:80])
                print('  PT: %s' % r['pt'][:80])
                print()
