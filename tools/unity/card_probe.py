"""Sonda dos cards de live (texturas so-texto, fundo transparente).

Lista componentes de tinta (alpha>25) com bbox, area e cor mediana, para eu
saber qual bloco e' o CJK e qual e' o texto em ingles que deve ser preservado.
"""
import os, sys
import numpy as np
from PIL import Image
from scipy import ndimage

WT = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"
CUR = os.path.join(WT, "_scan_cur")
PIDS = [int(x) for x in sys.argv[1:]] or [27, 28, 83, 104, 54, 296, 307, 41]

for pid in PIDS:
    p = os.path.join(CUR, "cur_%d.png" % pid)
    im = Image.open(p).convert("RGBA")
    a = np.asarray(im)
    al = a[..., 3]
    ink = al > 25
    lab, n = ndimage.label(ndimage.binary_closing(ink, np.ones((9, 9))), structure=np.ones((3, 3)))
    print("=== pid %d %s  %s  ink=%d px" % (pid, "", im.size, int(ink.sum())))
    comps = []
    for i in range(1, n + 1):
        m = lab == i
        ar = int(m.sum())
        if ar < 4000:
            continue
        ys, xs = np.nonzero(m)
        bb = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
        col = [int(np.median(a[..., c][m])) for c in range(3)]
        comps.append((ar, bb, col))
    for ar, bb, col in sorted(comps, reverse=True)[:6]:
        print("   comp area=%-7d bbox=%-26s cor=%s" % (ar, bb, col))
