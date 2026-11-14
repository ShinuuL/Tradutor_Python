import re
with open('check_output_final2.txt', encoding='utf-16', errors='replace') as f:
    content = f.read()

for l in content.splitlines():
    if 'aprovadas' in l:
        print('SUMMARY:', l.strip())
