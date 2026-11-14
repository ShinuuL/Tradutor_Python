import json, re, collections

base = r'C:\Users\kinga\AppData\Local\Temp\opencode\gtrans'
rows = json.load(open(base + r'\dn_src.json', encoding='utf-8'))

def cls(r):
    f = r['field']
    f0 = f.split('[')[0]
    if r['file'] == 'sharedassets0.assets':
        return 'store' if f.startswith('stores') else 'item'
    if r['file'] == 'sharedassets5.assets':
        return 'item'
    if r['file'] == 'level2':
        return 'node'
    if r['file'] == 'level4':
        return 'streamtext'
    if r['file'] == 'sharedassets2.assets':
        if f0.startswith('actions'):
            return 'haction'
        if f0.startswith('layerSlots'):
            return 'layer'
        if f0.startswith('nodes') or f0.startswith('eventNodes'):
            return 'node'
        return 'quickaction'
    return '?'

bytext = collections.OrderedDict()
for r in rows:
    c = cls(r)
    e = bytext.setdefault(r['text'], {'text': r['text'], 'classes': set(), 'files': set(), 'fields': set(), 'n': 0})
    e['classes'].add(c)
    e['files'].add(r['file'])
    e['fields'].add(re.sub(r'\[\d+\]', '[]', r['field']))
    e['n'] += 1

# extra: level4 stopComments comment (visible), collected manually
extra = {'text': '太棒了！绝对会爆火的预感！', 'classes': {'streamcomment'}, 'files': {'level4'},
         'fields': {'stopComments[].message'}, 'n': 1}
bytext[extra['text']] = extra

order = {'item': 0, 'store': 1, 'quickaction': 2, 'node': 3, 'haction': 4, 'layer': 5, 'streamtext': 6, 'streamcomment': 7, '?': 9}
items = sorted(bytext.values(), key=lambda e: (min(order.get(c, 9) for c in e['classes']), -e['n'], e['text']))

out = []
with open(base + r'\dn_strings.tsv', 'w', encoding='utf-8') as fh:
    fh.write("class\tocc\tfiles\ttext\n")
    for e in items:
        c = '/'.join(sorted(e['classes'], key=lambda x: order.get(x, 9)))
        fl = ','.join(sorted(e['files']))
        fh.write(f"{c}\t{e['n']}\t{fl}\t{e['text']}\n")
        out.append({'class': c, 'n': e['n'], 'files': sorted(e['files']), 'fields': sorted(e['fields']), 'text': e['text']})

json.dump(out, open(base + r'\dn_strings.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print("strings:", len(out))
c = collections.Counter(o['class'] for o in out)
print(dict(c))
for o in out[:300]:
    print(f"{o['class']:12s} x{o['n']:<4d} {o['text']}")
