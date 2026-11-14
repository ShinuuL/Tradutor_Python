import re
with open('check_output.txt', encoding='utf-16', errors='replace') as f:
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

# Show last line (summary)
lines = content.splitlines()
for l in lines:
    if 'aprovadas' in l:
        print('SUMMARY:', l.strip())
