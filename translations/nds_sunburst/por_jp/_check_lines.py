import json, re

def find_errors_in_file(path):
    with open(path, encoding='utf-8') as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            pt = r['pt']
            jp = r['jp']
            jp_lines = jp.count('{BR}') + 1
            pt_lines = pt.count('{BR}') + 1
            if pt_lines > jp_lines:
                print('g%d i%d: JP linhas=%d PT linhas=%d' % (r['g'], r['i'], jp_lines, pt_lines))
                print('  JP: %s' % jp[:120])
                print('  PT: %s' % pt[:120])
                print()

print("=== g49 linhas demais ===")
find_errors_in_file('translations/nds_sunburst/por_jp/g49.jsonl')
print("=== g50 linhas demais ===")
find_errors_in_file('translations/nds_sunburst/por_jp/g50.jsonl')
print("=== g51 linhas demais ===")
find_errors_in_file('translations/nds_sunburst/por_jp/g51.jsonl')
