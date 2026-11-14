import re
with open('check_output_v12.txt', encoding='utf-16', errors='replace') as f:
    content = f.read()
errors_by_g = {}
current_g = None
current_i = None
for line in content.splitlines():
    m = re.match(r'(g\d+) i(\d+):', line)
    if m:
        current_g = m.group(1)
        current_i = int(m.group(2))
        if current_g in ['g49', 'g50', 'g51']:
            print('\n=== %s i%d ===' % (current_g, current_i))
    elif current_g in ['g49', 'g50', 'g51'] and line.strip():
        print('  %s' % line.strip()[:120])
