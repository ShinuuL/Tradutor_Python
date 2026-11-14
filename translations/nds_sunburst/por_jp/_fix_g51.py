import pathlib

for f in sorted(pathlib.Path('translations/nds_sunburst/por_jp').glob('_g51_*.tsv')):
    t = f.read_text(encoding='utf-8')
    t = t.replace('{BR>', '{BR}')
    linhas = t.split('\n')
    novas = []
    for linha in linhas:
        if '|' in linha:
            idx, pt = linha.split('|', 1)
            pt = pt.replace('|', '⁄')
            novas.append(idx + '|' + pt)
        else:
            novas.append(linha)
    t = '\n'.join(novas)
    f.write_text(t, encoding='utf-8')
    print('corrigido:', f.name)

print('feito')
