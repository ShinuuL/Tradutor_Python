import pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g50.jsonl')
t = p.read_text(encoding='utf-8')
# Encontrar caracteres especiais
especiais = set()
for ch in t:
    if ord(ch) > 127:
        especiais.add(ch)
print(f'Caracteres especiais em g50: {len(especiais)}')
for c in sorted(especiais):
    print(f'  U+{ord(c):04X} {repr(ch)}')
print()
print('Primeiros 500 caracteres:')
print(repr(t[:500]))
