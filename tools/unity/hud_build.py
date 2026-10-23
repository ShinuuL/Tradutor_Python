"""Rotulos do HUD do minigame da live (texto branco sobre transparente).

As texturas 240/285/301/308 sao so texto (alfa = glifo + antialias), entao o
redesenho e' feito do zero: canvas novo, fonte manuscrita do jogo (Segoe Print
Bold), branco, centralizado e ajustado para caber no mesmo tamanho de textura.

Grava texstage/preview/resources__<pid>_{before,after}.png (install_list.py).
Uso: py -3.14 hud_build.py
"""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFont

WT = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"
CUR = os.path.join(WT, "_scan_cur")
PREV = os.path.join(WT, "texstage", "preview")
FONT = r"C:\Windows\Fonts\segoeprb.ttf"   # Segoe Print Bold (fonte manuscrita do jogo)

# pid -> texto
ALVOS = {
    240: "Combo:",
    285: "Score:",
    301: "Miss:",
    308: "Correct:",
}


def fit_size(txt, maxw, maxh):
    size = maxh + 20
    while size > 8:
        f = ImageFont.truetype(FONT, size)
        d = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
        bb = d.textbbox((0, 0), txt, font=f)
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        if w <= maxw and h <= maxh:
            return size, f, bb, w, h
        size -= 1
    raise RuntimeError("nao coube: %s" % txt)


def build(pid):
    txt = ALVOS[pid]
    src = Image.open(os.path.join(CUR, "cur_%d.png" % pid)).convert("RGBA")
    W, H = src.size
    src.save(os.path.join(PREV, "resources__%d_before.png" % pid))
    size, f, bb, w, h = fit_size(txt, W - 8, H - 4)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.text(((W - w) / 2 - bb[0], (H - h) / 2 - bb[1]), txt, font=f,
           fill=(255, 255, 255, 255))
    img.save(os.path.join(PREV, "resources__%d_after.png" % pid))
    print("   %-10s %dx%d size=%-3d texto %dx%d" % (txt, W, H, size, w, h))


if __name__ == "__main__":
    for pid in sorted(ALVOS):
        build(pid)
    print("ok")
