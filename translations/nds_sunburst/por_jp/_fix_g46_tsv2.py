import pathlib

for f in sorted(pathlib.Path('translations/nds_sunburst/por_jp').glob('_g46_*.tsv')):
    t = f.read_text(encoding='utf-8')
    t2 = (t.replace('{BR>', '{BR}')
             .replace('<BR>', '{BR}')
             .replace('{br>', '{BR}')
             .replace('<br>', '{BR}')
             .replace('~', '')
             .replace('～', '')
             .replace('，', ',')
             .replace('ō', 'o')
             .replace('的', '')
             .replace('?', '？'))
    if t2 != t:
        f.write_text(t2, encoding='utf-8')
        print('corrigido:', f.name)

print('feito')
