import pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g46.jsonl')
t = p.read_text(encoding='utf-8')
t2 = t.replace('?', '？')
# Remover { solto (não seguido por BR)
t2 = t2.replace('{BR}', '|BR|')  # proteger {BR} válidas
t2 = t2.replace('{', '')          # remover { restantes
t2 = t2.replace('|BR|', '{BR}')   # restaurar {BR} válidas
p.write_text(t2, encoding='utf-8')
print('corrigido ? e {')
