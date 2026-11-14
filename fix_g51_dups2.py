import json, pathlib

path = 'translations/nds_sunburst/por_jp/g51.jsonl'
lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
seen = {}
out = []
removed = 0
for line in lines:
    if not line.strip():
        continue
    r = json.loads(line)
    key = r['i']
    if key in seen:
        # Keep the one that matches JP structure better
        old = seen[key]
        old_pt_lines = old['pt'].count('{BR}') + 1
        new_pt_lines = r['pt'].count('{BR}') + 1
        jp_lines = r['jp'].count('{BR}') + 1
        # Keep the one closer to JP line count
        if abs(new_pt_lines - jp_lines) < abs(old_pt_lines - jp_lines):
            out.remove(json.dumps(old, ensure_ascii=False))
            out.append(json.dumps(r, ensure_ascii=False))
            seen[key] = r
        removed += 1
    else:
        seen[key] = True
        out.append(json.dumps(r, ensure_ascii=False))

out.sort(key=lambda l: json.loads(l)['i'])
pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
print('g51.jsonl: %d entradas, %d duplicatas removidas' % (len(out), removed))
