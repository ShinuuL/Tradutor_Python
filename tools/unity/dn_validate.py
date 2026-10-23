import json, re

base = r'C:\Users\kinga\AppData\Local\Temp\opencode\gtrans'
src = [o['text'] for o in json.load(open(base + r'\dn_strings.json', encoding='utf-8'))]
en = json.load(open(base + r'\dn_en.json', encoding='utf-8'))

print("chaves:", len(en), "esperado:", len(src))
falt = [s for s in src if s not in en]
extra = [k for k in en if k not in set(src)]
print("faltando:", falt)
print("sobrando:", extra)

CJK = re.compile(r'[\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]')
bad = {k: v for k, v in en.items() if CJK.search(v)}
print("valores com CJK:", bad)
print("valores com nao-ASCII fora de CJK:")
for k, v in en.items():
    na = [c for c in v if ord(c) > 127]
    if na:
        print("   ", k, "->", v, na)

# duplicados de traducao (mesmo ingles para chineses diferentes) - apenas informativo
rev = {}
for k, v in en.items():
    rev.setdefault(v, []).append(k)
dups = {v: ks for v, ks in rev.items() if len(ks) > 1}
print("traducoes repetidas:", json.dumps(dups, ensure_ascii=False)[:800])

# lista completa para revisao
print("=== mapa final ===")
for k in src:
    print(f"   {k}  ->  {en.get(k)}")
