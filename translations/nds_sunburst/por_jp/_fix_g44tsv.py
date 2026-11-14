import pathlib

for f in sorted(pathlib.Path('translations/nds_sunburst/por_jp').glob('_g44_*.tsv')):
    t = f.read_text(encoding='utf-8')
    t2 = (t.replace('{BR>', '{BR}')
             .replace('~', '')
             .replace('♥', '')
             .replace('"', ''))
    if t2 != t:
        f.write_text(t2, encoding='utf-8')
        print('corrigido:', f.name)
