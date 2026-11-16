import re
with open('check_output_v24.txt', encoding='utf-16', errors='replace') as f:
    content = f.read()

current_g = None
current_i = None
for line in content.splitlines():
    m = re.match(r'(g\d+) i(\d+):', line)
    if m:
        current_g = m.group(1)
        current_i = int(m.group(2))
    elif current_g in ['g45', 'g46'] and 'tags diferentes' in line:
        print('=== g%s i%s ===' % (current_g, current_i))
        print('  %s' % line.strip()[:150])
