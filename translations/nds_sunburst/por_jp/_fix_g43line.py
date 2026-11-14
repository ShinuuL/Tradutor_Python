import json, pathlib

p = pathlib.Path('translations/nds_sunburst/por_jp/g43.jsonl')
lotes = [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]

BR = '{BR}'
lotes[160]['pt'] = ('Bem-vindo, {0xFFED}…'+BR+
                    'Estávamos esperando…'+BR+
                    'Por que um'+BR+
                    '{0xFFEE}Real Being{0xFFEE} como você'+BR+
                    'se opõe a nós, que somos'+BR+
                    'existências divinas no'+BR+
                    '{0xFFEE}Mundo Digital{0xFFEE}？'+BR+
                    'Ainda não entendo, mas…'+BR+
                    'Mas agora…')

p.write_text(
    '\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n',
    encoding='utf-8',
)
print('corrigido linha 160 do g43')
