import json

def count_nonempty_lines(text):
    partes = text.split('{BR}')
    return len([p for p in partes if p.strip()])

def count_br_lines(text):
    return text.count('{BR}') + 1

# Check g49 i1
with open('translations/nds_sunburst/por_jp/g49.jsonl', encoding='utf-8') as f:
    for line in f:
        r = json.loads(line)
        if r['g'] == 49 and r['i'] == 1:
            pt = r['pt']
            jp = r['jp']
            print('g49 i1:')
            print('  JP br_lines=%d nonempty=%d' % (count_br_lines(jp), count_nonempty_lines(jp)))
            print('  PT br_lines=%d nonempty=%d' % (count_br_lines(pt), count_nonempty_lines(pt)))
            print('  PT repr: %r' % pt[:200])
            break

# Check a few entries with linhas demais from the check output
print()
print("=== Verificando entradas com linhas demais ===")
for g, i in [(49, 1), (49, 23), (50, 189), (51, 0)]:
    with open('translations/nds_sunburst/por_jp/g%d.jsonl' % g, encoding='utf-8') as f:
        for line in f:
            r = json.loads(line)
            if r['g'] == g and r['i'] == i:
                pt = r['pt']
                jp = r['jp']
                print('g%d i%d: JP br=%d nonempty=%d | PT br=%d nonempty=%d' % (
                    g, i,
                    count_br_lines(jp), count_nonempty_lines(jp),
                    count_br_lines(pt), count_nonempty_lines(pt)))
                break
