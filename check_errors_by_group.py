import re
with open('check_output_v5.txt', encoding='utf-16', errors='replace') as f:
    content = f.read()

# Extract error entries by group
current_g = None
errors_by_g = {}
for line in content.splitlines():
    m = re.match(r'(g\d+) i\d+:', line)
    if m:
        current_g = m.group(1)
        errors_by_g[current_g] = errors_by_g.get(current_g, 0) + 1

for g in sorted(errors_by_g.keys()):
    print(g, errors_by_g[g])
