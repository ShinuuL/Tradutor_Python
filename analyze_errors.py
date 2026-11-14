import re
with open('check_output_v18.txt', encoding='utf-16', errors='replace') as f:
    content = f.read()

errors_by_g = {}
current_g = None
current_i = None
for line in content.splitlines():
    m = re.match(r'(g\d+) i(\d+):', line)
    if m:
        current_g = m.group(1)
        current_i = int(m.group(2))
        errors_by_g[current_g] = errors_by_g.get(current_g, 0) + 1

# Show all groups with errors, sorted
for g in sorted(errors_by_g.keys()):
    print(g, errors_by_g[g])

print()
print('Total groups with errors:', len(errors_by_g))
print('Total errors:', sum(errors_by_g.values()))
print('My groups (g49+g50+g51):', errors_by_g.get('g49',0) + errors_by_g.get('g50',0) + errors_by_g.get('g51',0))
