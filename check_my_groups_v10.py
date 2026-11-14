import re
with open('check_output_v10.txt', encoding='utf-16', errors='replace') as f:
    content = f.read()
current_g = None
for line in content.splitlines():
    m = re.match(r'(g\d+) i\d+:', line)
    if m:
        current_g = m.group(1)
        if current_g in ['g49', 'g50', 'g51']:
            print('\n=== %s ===' % current_g)
    elif current_g in ['g49', 'g50', 'g51'] and line.strip():
        print('  %s' % line.strip()[:150])
