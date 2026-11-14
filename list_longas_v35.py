import re
with open('check_output_v35.txt', encoding='utf-16', errors='replace') as f:
    content = f.read()

current_g = None
current_i = None
for line in content.splitlines():
    m = re.match(r'g(\d+) i(\d+):', line)
    if m:
        current_g = m.group(1)
        current_i = int(m.group(2))
    elif current_g in ['39', '40', '45', '46'] and 'larga demais' in line:
        px = re.search(r'(\d+) px', line)
        linha_num = line.split('linha ')[1].split(' ')[0]
        print('g%s i%s: linha %s larga demais: %s px' % (current_g, current_i, linha_num, px.group(1) if px else '?'))
