import pathlib

for f in sorted(pathlib.Path('translations/nds_sunburst/por_jp').glob('_g48_*.tsv')):
    lines = f.read_text(encoding='utf-8').splitlines()
    indices = [l.split('|')[0] for l in lines if l.strip()]
    print(f.name, len(lines), 'idx:', indices[:3], '...', indices[-1] if indices else '')
