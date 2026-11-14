"""GATE das 4 abas: prova que a escrita nao mexeu em nada fora dos blocos previstos.

1) resources.assets: tamanho e lista (tipo, path_id) identicos ao backup .pre
2) diff byte a byte de resources.assets: TODA faixa divergente tem de estar dentro
   de uma regiao permitida (54 texturas ja instaladas + as 4 abas novas)
3) resources.assets.resS: re-decodifica texturas streamed que NAO foram tocadas
   (71, 147, 25, 294) e compara pixel a pixel com o PNG salvo antes -> prova que
   o .resS continua integro fora do bloco da aba 72
"""
import os, json, gc
import numpy as np
import UnityPy
from PIL import Image

GAME = r"D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-"
DATA = os.path.join(GAME, "V_ikusei_Data")
WT = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"
BK = os.path.join(WT, "texbackup")
SCAN = os.path.join(WT, "_scan_tex")

ra = os.path.join(DATA, "resources.assets")
pre = os.path.join(BK, "resources.assets.pre")

print("=== 1. tamanho / objetos ===")
print("  resources.assets  pre=%d atual=%d  %s"
      % (os.path.getsize(pre), os.path.getsize(ra),
         "IGUAL" if os.path.getsize(pre) == os.path.getsize(ra) else "DIFERENTE!"))
e1 = UnityPy.load(pre)
ids1 = [(o.type.name, o.path_id) for o in e1.objects]
del e1; gc.collect()
e2 = UnityPy.load(ra)
ids2 = [(o.type.name, o.path_id) for o in e2.objects]
del e2; gc.collect()
print("  objetos pre=%d atual=%d  %s" % (len(ids1), len(ids2),
      "IDENTICOS" if ids1 == ids2 else "DIFERENTES!"))

print()
print("=== 2. faixas divergentes x regioes permitidas ===")
permitidas = []
for f in ("texoffsets.json", "dxt1_offsets.json"):
    p = os.path.join(WT, f)
    if os.path.exists(p):
        for r in json.load(open(p, encoding="utf-8")):
            if r.get("file") == "resources.assets" and r.get("abs_offset") is not None and not r.get("skip"):
                permitidas.append((int(r["abs_offset"]), int(r["abs_offset"]) + int(r["block_len"]), r.get("key", "?")))
tabs = json.load(open(os.path.join(WT, "texstage", "tabs_install.json"), encoding="utf-8"))
for r in tabs:
    if r["arquivo"] == "resources.assets":
        permitidas.append((int(r["abs_offset"]), int(r["abs_offset"]) + int(r["block_len"]), "aba %d" % r["pid"]))
permitidas.sort()

faixas = []
a = np.fromfile(pre, dtype=np.uint8)
b = np.fromfile(ra, dtype=np.uint8)
assert a.shape == b.shape, (a.shape, b.shape)
dif = a != b
print("  bytes divergentes: %d de %d" % (int(dif.sum()), a.size))
idx = np.nonzero(dif)[0]
if len(idx):
    s = p = int(idx[0])
    for x in idx[1:]:
        x = int(x)
        if x != p + 1:
            faixas.append((s, p + 1)); s = x
        p = x
    faixas.append((s, p + 1))
print("  faixas contiguas: %d" % len(faixas))
fora = []
for (s, e) in faixas:
    ok = [k for (ps, pe, k) in permitidas if s >= ps and e <= pe]
    if not ok:
        fora.append((s, e))
print("  faixas FORA do previsto: %d %s" % (len(fora), fora[:5]))
cob = sum(e - s for (s, e) in faixas)
print("  resumo: %d/%d bytes divergentes dentro das regioes previstas" % (cob - sum(e - s for s, e in fora), cob))

print()
print("=== 3. resS integro fora da aba 72 (re-decode de streamed nao tocadas) ===")
QUADS = [(71, "スキルツリーピンク青配置テンプレ"), (147, "スキルツリー枝"),
         (294, "タイトル画面"), (25, "ご飯用イラスト")]
env = UnityPy.load(ra)
objs = {o.path_id: o for o in env.objects if o.type.name == "Texture2D"}
ok = 0
for pid, nome in QUADS:
    try:
        img = objs[pid].read().image.convert("RGBA")
    except Exception as ex:
        print("  %-4d %-28s ERRO ao decodificar: %r" % (pid, nome, ex)); continue
    cand = [f for f in os.listdir(SCAN) if "_%d_" % pid in f and f.endswith(".png")]
    if not cand:
        print("  %-4d %-28s size=%s (sem PNG de referencia -> so decode)" % (pid, nome, img.size)); continue
    ref = Image.open(os.path.join(SCAN, cand[0])).convert("RGBA")
    if ref.size != img.size:
        print("  %-4d %-28s size difere do PNG (%s vs %s)" % (pid, nome, img.size, ref.size)); continue
    eq = img.tobytes() == ref.tobytes()
    nd = int((np.asarray(img) != np.asarray(ref)).any(axis=2).sum())
    print("  %-4d %-28s %s px_divergentes=%d" % (pid, nome, "IDENTICA" if eq else "DIFERENTE", nd))
    ok += 1 if eq else 0
del objs, env
gc.collect()
print("  streamed identicas: %d/%d" % (ok, len(QUADS)))
