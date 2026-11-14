"""Aplica overrides de consistencia no dn_en.json e grava dn_en_final.json.

Motivo dos overrides: alinhar com o vocabulario ja instalado no jogo
(glossario do dialogo, textos da DLL ja traduzidos e descricoes dos itens
que ja estao em ingles nos assets).
"""
import json, re

base = r'C:\Users\kinga\AppData\Local\Temp\opencode\gtrans'
en = json.load(open(base + r'\dn_en.json', encoding='utf-8'))

OV = {
    # glossario do dialogo: 内裤 -> panties
    '内裤': 'Panties',
    '脱下内裤': 'Take Off Panties',
    '褪下内裤': 'Pull Down Panties',
    '穿回内裤': 'Put Panties Back On',
    '穿上内裤': 'Put On Panties',
    # resultMessage do item ja instalado: "Used an energy tonic."
    '精力剂': 'Energy Tonic',
    # glossario: 大腿 -> thighs
    '大腿': 'Thighs',
    # glossario (adult): 润滑液 -> lube
    '润滑液': 'Lube',
    # descricoes dos livros ja instaladas usam Beginner/Intermediate/Advanced
    '工作效率之书 初级': 'Work Efficiency Book (Beginner)',
    '工作效率之书 中级': 'Work Efficiency Book (Intermediate)',
    '工作效率之书 高级': 'Work Efficiency Book (Advanced)',
    '休息之书 初级': 'Rest Book (Beginner)',
    '休息之书 中级': 'Rest Book (Intermediate)',
    '休息之书 高级': 'Rest Book (Advanced)',
    'H的秘诀 初级': 'H Point Book (Beginner)',
    'H的秘诀 中级': 'H Point Book (Intermediate)',
    'H的秘诀 高级': 'H Point Book (Advanced)',
    # familia doggy consistente (glossario: 站立后入 -> standing doggy style)
    '后入位': 'Doggy Style',
    '站立后入': 'Standing Doggy Style',
    '睡姿后入': 'Lying Doggy Style',
    '后入姿势解锁': 'Doggy Style Unlock',
    # node curto
    '遮眼道具': 'Blindfold Item',
    # nome das lojas igual ao da textura ja instalada (テクスチャ: Electronics/Pharmacy/Supermarket/Bookstore)
    '电器店': 'Electronics',
    # 'V' = VTuber (VTuber服装 / VTuber Outfit)
    '穿上V外套': 'Put On VTuber Jacket',
    '脱下V外套': 'Take Off VTuber Jacket',
    '穿上V短裙': 'Put On VTuber Skirt',
    '脱下V短裙': 'Take Off VTuber Skirt',
    '穿上V过膝袜': 'Put On VTuber Thighhighs',
    '脱下V过膝袜': 'Take Off VTuber Thighhighs',
}

src = [o['text'] for o in json.load(open(base + r'\dn_strings.json', encoding='utf-8'))]
falt = [k for k in OV if k not in src]
if falt:
    raise SystemExit(f"override com chave inexistente: {falt}")

n = 0
for k, v in OV.items():
    if en[k] != v:
        print(f"  override {k}: {en[k]!r} -> {v!r}")
        en[k] = v
        n += 1
print("overrides aplicados:", n)

CJK = re.compile(r'[\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]')
assert not [k for k, v in en.items() if CJK.search(v)], "sobrou CJK"
assert len(en) == len(src) == 208

json.dump(en, open(base + r'\dn_en_final.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

# relatorio de risco: largura do rotulo em ingles vs original (CJK ~ 2 colunas)
print("\n=== risco de estouro (largura normalizada) ===")
rows = []
for o in json.load(open(base + r'\dn_strings.json', encoding='utf-8')):
    s = o['text']
    wsrc = sum(2 if CJK.match(c) else 1 for c in s)
    wdst = len(en[s])
    rows.append((wdst - wsrc, wsrc, wdst, o['class'], s, en[s]))
rows.sort(reverse=True)
for d, a, b, c, s, t in rows[:25]:
    print(f"  {d:+3d} ({a}->{b}) [{c:12s}] {s}  ->  {t}")
print("  ...")
for d, a, b, c, s, t in rows[-3:]:
    print(f"  {d:+3d} ({a}->{b}) [{c:12s}] {s}  ->  {t}")
print("\nmaior ganho de largura:", rows[0][0], " chars")
