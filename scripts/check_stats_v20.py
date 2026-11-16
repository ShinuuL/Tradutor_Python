import re
with open('check_output_v20.txt', encoding='utf-16', errors='replace') as f:
    content = f.read()

tags = len(re.findall(r'tags diferentes', content))
larga = len(re.findall(r'larga demais', content))
demais = len(re.findall(r'linhas demais', content))
vazia = len(re.findall(r'linha \d+ vazia', content))
espaco = len(re.findall(r'espaco sobrando', content))
print('tags diferentes:', tags)
print('larga demais:', larga)
print('linhas demais:', demais)
print('linha vazia:', vazia)
print('espaco sobrando:', espaco)
for l in content.splitlines():
    if 'aprovadas' in l:
        print('SUMMARY:', l.strip())

# Analisar por grupo
errors_by_g = {}
current_g = None
current_i = None
for line in content.splitlines():
    m = re.match(r'(g\d+) i(\d+):', line)
    if m:
        current_g = m.group(1)
        current_i = int(m.group(2))
        errors_by_g[current_g] = errors_by_g.get(current_g, 0) + 1

for g in sorted(errors_by_g.keys()):
    print(g, errors_by_g[g])
print()
print('My groups (g49+g50+g51):', errors_by_g.get('g49',0) + errors_by_g.get('g50',0) + errors_by_g.get('g51',0))
