import re
with open('check_output_v31.txt', encoding='utf-16', errors='replace') as f:
    content = f.read()

current_g = None
current_i = None
for line in content.splitlines():
    m = re.match(r'(g\d+) i(\d+):', line)
    if m:
        current_g = m.group(1)
        current_i = int(m.group(2))
        if current_g in ['g45', 'g46']:
            print('\n=== %s i%d ===' % (current_g, current_i))
    elif current_g in ['g45', 'g46'] and 'larga demais' in line:
        print('  %s' % line.strip()[:120])
