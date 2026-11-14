import pathlib, re

p = pathlib.Path('translations/nds_sunburst/por_jp/g46.jsonl')
t = p.read_text(encoding='utf-8')
# Remover { solto (não seguido por 0x ou BR})
t2 = re.sub(r'\{(?![0xBR])', '', t)
p.write_text(t2, encoding='utf-8')
print('corrigido { solto')
