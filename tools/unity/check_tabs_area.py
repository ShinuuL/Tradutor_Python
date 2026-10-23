"""Confere que a escrita mudou APENAS a area do rotulo de cada aba.

Para cada aba: decodifica o estado atual e compara com o PNG _before (original).
O bbox dos pixels divergentes tem de caber no retangulo do rotulo (rect + grow=6).
"""
import os, json
import numpy as np
import UnityPy
from PIL import Image

GAME = r"D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-"
DATA = os.path.join(GAME, "V_ikusei_Data")
WT = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"
PREV = os.path.join(WT, "texstage", "preview")
RECTS = {149: (13, 17, 168, 55), 117: (207, 17, 362, 55), 248: (578, 17, 734, 55), 72: (390, 17, 545, 55)}
GROW = 6

env = UnityPy.load(os.path.join(DATA, "resources.assets"))
objs = {o.path_id: o for o in env.objects if o.type.name == "Texture2D"}
tudo_ok = True
for pid, rect in RECTS.items():
    cur = np.asarray(objs[pid].read().image.convert("RGBA")).astype(np.int16)
    bef = np.asarray(Image.open(os.path.join(PREV, "resources__%d_before.png" % pid)).convert("RGBA")).astype(np.int16)
    dif = (np.abs(cur - bef) > 0).any(axis=2)
    n = int(dif.sum())
    if n == 0:
        print("%d: SEM DIFERENCA (?)" % pid); tudo_ok = False; continue
    yy, xx = np.nonzero(dif)
    bb = (int(xx.min()), int(yy.min()), int(xx.max()) + 1, int(yy.max()) + 1)
    lim = (rect[0] - GROW - 2, rect[1] - GROW - 2, rect[2] + GROW + 2, rect[3] + GROW + 2)
    dentro = bb[0] >= lim[0] and bb[1] >= lim[1] and bb[2] <= lim[2] and bb[3] <= lim[3]
    sobra = int(dif.sum()) - int(dif[lim[1]:lim[3], lim[0]:lim[2]].sum())
    print("%-4d px_alterados=%-6d bbox=%s  limite=%s  %s (px fora do limite=%d)"
          % (pid, n, bb, lim, "OK" if dentro else "VAZOU", sobra))
    tudo_ok = tudo_ok and dentro and sobra == 0
del objs, env
print("RESULTADO:", "PASS" if tudo_ok else "FAIL")
