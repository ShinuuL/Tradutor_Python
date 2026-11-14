import pathlib

# Substituir ⁄ por - em todos os TSVs do g51
for f in sorted(pathlib.Path('translations/nds_sunburst/por_jp').glob('_g51_*.tsv')):
    t = f.read_text(encoding='utf-8')
    t = t.replace('⁄', '-')
    f.write_text(t, encoding='utf-8')
    print('corrigido:', f.name)

print('feito')
