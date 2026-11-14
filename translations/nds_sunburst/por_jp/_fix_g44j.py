import json, pathlib

unicos = {}
for l in pathlib.Path('reports/nds_sunburst/unicos.jsonl').read_text(encoding='utf-8').splitlines():
    if not l.strip(): continue
    r = json.loads(l)
    unicos[(r['g'], r['jp'])] = r['i']

p = pathlib.Path('translations/nds_sunburst/por_jp/g44.jsonl')
lotes = [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]

BR = '{BR}'

novos = {}
for r in lotes:
    i = unicos.get((44, r['jp']))
    if i in (10,15,17,18,31,47,117,118,132,137,147,151,153,162):
        novos[i] = r

# i10: 4 linhas
r = novos[10]
r['pt'] = ('Você é o salvador da'+BR+
           '{0xFFEE}DarkMoon City{0xFFEE} e da'+BR+
           '{0xFFEE}Sunshine City{0xFFEE}。'+BR+
           'Obrigado de verdade。')

# i15: encurtar linha 1
r = novos[15]
r['pt'] = ('{0xFFED}.… Conte comigo daqui em diante。')

# i17: adicionar {0x00FB}
r = novos[17]
r['pt'] = r['pt'].replace('fiquei meio envergonhado, nyan', 'fiquei meio envergonhado, nyan{0x00FB}')

# i18: adicionar {0x00FB}
r = novos[18]
r['pt'] = r['pt'].replace('e se esforce mais, nyan', 'e se esforce mais, nyan{0x00FB}')

# i31: adicionar {0xFFED}
r = novos[31]
r['pt'] = ('{0xFFED} O Ofanimon de repente te'+BR+
           'enviou…'+BR+
           'Ele te ouviu？ Ou…'+BR+
           'Não há um Tamer melhor…？'+BR+
           'A Union é mesmo inútil？')

# i47: adicionar 2 tags {0xFFEE}
r = novos[47]
r['pt'] = ('Aff… faz sentido…'+BR+
           'Então era isso que o'+BR+
           'Susanoomon quis dizer'+BR+
           'sobre o {0xFFEE}incidente Chrono{0xFFEE}。')

# i117: adicionar 2 tags {0xFFEE}
r = novos[117]
r['pt'] = ('Ouvi que foi ótimo no'+BR+
           '{0xFFEE}incidente Chrono{0xFFEE}…')

# i118: 4 linhas
r = novos[118]
r['pt'] = ('Eu…'+BR+
           'Não adianta deixar para a'+BR+
           'Union。… Vou resolver logo。…'+BR+
           'Era o que eu ia fazer。')

# i132: 2 linhas
r = novos[132]
r['pt'] = ('O Pulsar e os outros também'+BR+
           'estão se esforçando。 Isso é só o começo。')

# i137: remover espaço sobrando
r = novos[137]
r['pt'] = r['pt'].replace('Light Fang{0xFFEE}, ', 'Light Fang{0xFFEE}')

# i147: 6 linhas, adicionar tags
r = novos[147]
r['pt'] = ('Esta luta de hoje…'+BR+
           'Não posso perder。…'+BR+
           'Como representante da Union，'+BR+
           'lutar contra eles…'+BR+
           'Eu mesma…'+BR+
           'Sou Sayó, a Tamer Platina da{0xFFEE}Night Crow{0xFFEE}。')

# i151: 6 linhas, corrigir tags
r = novos[151]
r['pt'] = ('VENCEDOR〜〜'+BR+
           'O {0xFFED} da'+BR+
           '{0xFFEE}Light Fang{0xFFEE}。…'+BR+
           'O campeão da Union é'+BR+
           'o {0xFFED} da'+BR+
           '{0xFFEE}Light Fang{0xFFEE}。…'+BR+
           'GREAT。… {0xFFED}。')

# i153: adicionar 2 pares {0xFFEE}
r = novos[153]
r['pt'] = ('{0xFFEE}Light Fang{0xFFEE}…'+BR+
           '{0xFFEE}Light Fang{0xFFEE}…')

# i162: encurtar linha 2
r = novos[162]
r['pt'] = ('Ah… Eles têm como lema'+BR+
           'os 3 princípios de'+BR+
           'amizade, cooperação e vitória…')

p.write_text(
    '\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n',
    encoding='utf-8',
)
print('corrigido', len(novos), 'entradas')
