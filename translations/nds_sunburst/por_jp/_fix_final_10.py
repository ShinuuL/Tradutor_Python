import json, pathlib

# Fixes para entradas existentes
fixes = {
    (49, 43): "Se possível… eu gostaria de…{BR}parece que um novo Tamer se{BR}tornou membro{BR}da Kurolon Shopping…{BR}primeiro temos que{BR}parar a contagem…{BR}precisamos do chefe da{BR}Kurolon Shopping…",
    (49, 51): "{0xFFED}Nós também… recebemos{BR}uma missão…acabamos de conversar{BR}com o Spike…",
    (49, 79): "{0xFFEE}{0xFFEE}Nós da Kurolon Shopping…{0xFFEE}{0xFFEE}{BR}se aceitarmos o{BR}trabalho…faremos qualquer{BR}coisa…o que você quiser…{0xFFEE}{0xFFEE}",
    (49, 158): "Você acredita na visão de um{BR}mundo onde humanos e Digimon vivem em paz…",
    (50, 181): "Quem destruiu a CITY… quem é{BR}aquele cara…não perdoarei…",
    (51, 130): "Não suba na cabeça ou fique{BR}satisfeito com isso…continue{BR}buscando mais… e se esforce…{0x0133}",
    (51, 161): "{0xFFEE}Aqui é a Shine Square…{BR}conecta com a Shine Hall…{0xFFEE} {0xFFEE}{0xFFEE}",
}

for (g, i), new_pt in fixes.items():
    path = 'translations/nds_sunburst/por_jp/g%d.jsonl' % g
    lines = pathlib.Path(path).read_text(encoding='utf-8').splitlines()
    found = False
    out = []
    for line in lines:
        if not line.strip():
            out.append(line)
            continue
        r = json.loads(line)
        if r['g'] == g and r['i'] == i:
            r['pt'] = new_pt
            found = True
        out.append(json.dumps(r, ensure_ascii=False))
    if found:
        pathlib.Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')
        print('g%d i%d: corrigido' % (g, i))
    else:
        print('g%d i%d: NAO ENCONTRADO' % (g, i))

# Adicionar entradas faltantes ao g51.jsonl (existem no mapa mas nao no fonte)
g51_path = 'translations/nds_sunburst/por_jp/g51.jsonl'
g51_lines = pathlib.Path(g51_path).read_text(encoding='utf-8').splitlines()
existing_i = set()
for line in g51_lines:
    if line.strip():
        r = json.loads(line)
        existing_i.add(r['i'])

# Ler do mapa ptbr.jsonl
new_entries = []
with open('translations/nds_sunburst/ptbr.jsonl', encoding='utf-8') as f:
    for line in f:
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get('group') == 51 and r.get('index') in [85, 111, 127]:
            if r['index'] not in existing_i:
                new_entries.append({'g': 51, 'i': r['index'], 'jp': r.get('jp', ''), 'pt': r.get('pt', '')})

for entry in new_entries:
    g51_lines.append(json.dumps(entry, ensure_ascii=False))
    print('g51 i%d: adicionado ao fonte' % entry['i'])

g51_lines.sort(key=lambda l: json.loads(l)['i'] if l.strip() else 0)
pathlib.Path(g51_path).write_text('\n'.join(g51_lines) + '\n', encoding='utf-8')
print('g51.jsonl atualizado com %d entradas' % len(g51_lines))
