import pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g49.jsonl')
t = p.read_text(encoding='utf-8')
linhas = t.splitlines()
if len(t) > 11:
    linha11 = linhas[10]  # linha 11 (índice 10)
    print(f'Linha 11: {repr(linha11[:200])}')
    for ch in linha11:
        if ord(ch) > 127:
            print(f'  Caractere: U+{ord(ch):04X} {repr(ch)}')
