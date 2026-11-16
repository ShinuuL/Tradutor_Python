import re
with open('check_output_final.txt', encoding='utf-16', errors='replace') as f:
    content = f.read()

current_g = None
current_i = None
for line in content.splitlines():
    m = re.match(r'g(\d+) i(\d+):', line)
    if m:
        current_g = m.group(1)
        current_i = int(m.group(2))
    elif current_g == '45' and 'tags diferentes' in line:
        print('g%s i%s: %s' % (current_g, current_i, line.strip()[:150]))
