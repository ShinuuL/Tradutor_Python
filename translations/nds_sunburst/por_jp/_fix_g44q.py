import json, pathlib

p44 = pathlib.Path('translations/nds_sunburst/por_jp/g44.jsonl')
lotes44 = [json.loads(l) for l in p44.read_text(encoding='utf-8').splitlines() if l.strip()]
BR = '{BR}'

for r in lotes44:
    # Encontrar i147 pelo pt atual
    if r['pt'].startswith('Esta luta de hoje…'):
        r['pt'] = ('Esta luta de hoje…'+BR+
                   'Não posso perder。…'+BR+
                   'Como representante da Union,'+BR+
                   'lutar contra eles…'+BR+
                   'Eu mesma…'+BR+
                   'Sou Sayó, a Tamer'+BR+
                   'Platina da{0xFFEE}Night Crow{0xFFEE}'.replace('Night Crow{0xFFEE}', 'Night Crow{0xFFEE}')+BR+
                   '{0xFFEE}Platina{0xFFEE} Sayó.。')
        break

p44.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes44)+'\n', encoding='utf-8')
print('corrigido g44 i147')
