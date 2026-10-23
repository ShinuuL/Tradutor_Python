"""Substitui blocos de texto nas telas de tutorial (imagens com texto assado).

Para cada bloco:
  1. acha a mascara do texto dentro do box (texto claro ou escuro)
  2. apaga: 'blur' = preenche com o fundo borrado (fundos suaves/gradientes)
            'flat' = pinta com uma cor chapada (faixas/listras de cor unica)
  3. escreve o texto em ingles centralizado no box

Grava texstage/preview/resources__<pid>_{before,after}.png para o install_list.py
(e install_dxt1.py quando a textura for DXT1).
Uso: py -3.14 tut_build.py [pid ...]
"""
import os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

WT = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"
CUR = os.path.join(WT, "_scan_cur")
PREV = os.path.join(WT, "texstage", "preview")
FONT = r"C:\Windows\Fonts\YuGothB.ttc"


def blur_fill(a, m, sigma=12):
    """preenche m com o fundo suavizado (convolucao normalizada)"""
    valid = (~m).astype(np.float32)
    img = a[..., :3].astype(np.float32)
    den = ndimage.gaussian_filter(valid, sigma)
    den[den < 1e-3] = 1e-3
    for c in range(3):
        num = ndimage.gaussian_filter(img[..., c] * valid, sigma)
        a[..., c][m] = np.clip((num / den)[m], 0, 255).astype(np.uint8)
    a[..., 3][m] = 255


def texto_mask(a, box, modo, thr, grow):
    x0, y0, x1, y1 = box
    sub = a[y0:y1, x0:x1, :3].astype(np.int16)
    if modo == "bright":
        m = sub.min(axis=2) > thr
    elif modo == "dark":
        m = sub.max(axis=2) < thr
    elif modo == "luma":
        lum = 0.299 * sub[..., 0] + 0.587 * sub[..., 1] + 0.114 * sub[..., 2]
        m = lum > thr
    elif modo == "hp":
        # passa-alta: texto contra QUALQUER fundo (claro ou escuro)
        g = ndimage.gaussian_filter(sub.astype(np.float32), (10, 10, 0))
        d = np.abs(sub - g).max(axis=2)
        m = d > thr
    elif modo == "hp_bright":
        # passa-alta + brilho minimo: texto branco sobre fundo colorido/escuro
        g = ndimage.gaussian_filter(sub.astype(np.float32), (10, 10, 0))
        d = np.abs(sub - g).max(axis=2)
        m = (d > thr) & (sub.min(axis=2) > grow)   # grow = brilho minimo aqui
        grow = 4
    else:
        raise ValueError(modo)
    m = ndimage.binary_dilation(m, iterations=grow)
    # limita ao box
    full = np.zeros(a.shape[:2], bool)
    full[y0:y1, x0:x1] = m
    return full


def escrever(a, txt, box, size, fill, align="center", spacing=0.22, sw=0):
    x0, y0, x1, y1 = box
    f = ImageFont.truetype(FONT, size)
    img = Image.fromarray(a, "RGBA")
    d = ImageDraw.Draw(img)
    sp = int(size * spacing)
    bb = d.multiline_textbbox((0, 0), txt, font=f, spacing=sp, align=align, stroke_width=sw)
    w, h = bb[2] - bb[0], bb[3] - bb[1]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    d.multiline_text((cx - w / 2 - bb[0], cy - h / 2 - bb[1]), txt, font=f,
                     fill=tuple(fill) + (255,), spacing=sp, align=align,
                     stroke_width=sw, stroke_fill=(0, 0, 0, 255) if sw else None)
    a[...] = np.asarray(img)
    return w, h


# ---------------------------------------------------------------- specs
# bloco: box, txt, size, fill, modo da mascara, thr, bg, sigma/bg_color
SPECS = {
    # ============ サムネ1 (pid 213): tutorial do minigame de capa, pagina 1 ==
    213: dict(nome="サムネ1", blocks=[
        dict(box=(430, 26, 1120, 94), txt="Let's finish the thumbnail!",
             size=40, fill=(120, 78, 78), modo="hp", thr=12, bg="auto"),
        dict(box=(150, 100, 320, 162), txt="Progress", size=44, fill=(60, 60, 60),
             modo="hp", thr=14, bg="auto"),
        dict(box=(565, 100, 735, 162), txt="Completion", size=44, fill=(60, 60, 60),
             modo="hp", thr=14, bg="auto"),
        dict(box=(900, 100, 1120, 162), txt="Time Left", size=44, fill=(60, 60, 60),
             modo="hp", thr=14, bg="auto"),
        dict(box=(250, 225, 1180, 580),
             txt="This is a game where you pick the text,\nbackground, pose and effects at the right\n"
                 "moment to build an image during the SNS\nevent. Let's make great material and\n"
                 "create eye-catching pictures!",
             size=36, fill=(255, 255, 255), modo="hp_bright", thr=14, grow=120,
             bg="blur", sigma=14),
    ]),

    # ============ サムネ2 (pid 195): pagina 2 — ranks das cores ==============
    195: dict(nome="サムネ2", blocks=[
        dict(box=(430, 26, 1120, 94), txt="Let's finish the thumbnail!",
             size=40, fill=(120, 78, 78), modo="hp", thr=12, bg="auto"),
        dict(box=(150, 100, 320, 162), txt="Progress", size=44, fill=(232, 226, 226),
             modo="hp", thr=14, bg="auto"),
        dict(box=(565, 100, 735, 162), txt="Completion", size=44, fill=(232, 226, 226),
             modo="hp", thr=14, bg="auto"),
        dict(box=(900, 100, 1120, 162), txt="Time Left", size=44, fill=(232, 226, 226),
             modo="hp", thr=14, bg="auto"),
        dict(box=(215, 740, 975, 875),
             txt="Slot colors have ranks:\nGreen S, Yellow A, Red B, Black C.",
             size=44, fill=(255, 255, 255), modo="hp_bright", thr=14, grow=120,
             bg="blur", sigma=14),
    ]),

    # ============ サムネ3 (pid 93): pagina 3 — timing do STOP ===============
    93: dict(nome="サムネ3", blocks=[
        dict(box=(430, 26, 1120, 94), txt="Let's finish the thumbnail!",
             size=40, fill=(120, 78, 78), modo="hp", thr=12, bg="auto"),
        dict(box=(150, 100, 320, 162), txt="Progress", size=44, fill=(232, 226, 226),
             modo="hp", thr=14, bg="auto"),
        dict(box=(565, 100, 735, 162), txt="Completion", size=44, fill=(232, 226, 226),
             modo="hp", thr=14, bg="auto"),
        dict(box=(900, 100, 1120, 162), txt="Time Left", size=44, fill=(232, 226, 226),
             modo="hp", thr=14, bg="auto"),
        dict(box=(1340, 690, 1980, 860),
             txt="Press STOP at the right moment\non the gauge to finish a\ngood-looking thumbnail!",
             size=34, fill=(255, 255, 255), modo="hp_bright", thr=14, grow=120,
             bg="blur", sigma=14),
    ]),

    # ============ 配信1 (pid 233): tutorial da live, pagina 1 ================
    233: dict(nome="配信1", blocks=[
        dict(box=(515, 15, 1515, 265),
             txt="In the stream minigame,\nswipe the comments that keep floating by\n"
                 "left or right to sort them out.",
             size=44, fill=(255, 255, 255), modo="hp_bright", thr=14, grow=120,
             bg="blur", sigma=14, spacing=0.55),
    ]),

    # ============ 配信2 (pid 313): tutorial da live, pagina 2 ================
    313: dict(nome="配信2", blocks=[
        dict(box=(675, 215, 1400, 482),
             txt="Swipe fan comments right\nSwipe hater comments left\n"
                 "Let's sort these comments one by one!",
             size=48, fill=(255, 255, 255), modo="hp_bright", thr=14, grow=120,
             bg="blur", sigma=14, spacing=0.62),
    ]),

    # ============ 配信3 (pid 166): tutorial da live, pagina 3 ================
    166: dict(nome="配信3", blocks=[
        dict(box=(12, 148, 1252, 212),
             txt="Sort comments fast and accurately to build your combo!",
             size=42, fill=(255, 255, 255), modo="hp_bright", thr=14, grow=120,
             bg="blur", sigma=14),
    ]),
}


def build(pid, verbose=True):
    spec = SPECS[pid]
    src = os.path.join(CUR, "cur_%d.png" % pid)
    im = Image.open(src).convert("RGBA")
    a = np.asarray(im).copy()
    for b in spec["blocks"]:
        m = texto_mask(a, b["box"], b["modo"], b["thr"], b.get("grow", 4))
        n = int(m.sum())
        if b["bg"] == "blur":
            blur_fill(a, m, b.get("sigma", 12))
        elif b["bg"] == "auto":
            # cor chapada amostrada do proprio fundo (faixas com brilho diferente
            # por pagina: a mesma cor fixa deixaria manchas claras)
            x0, y0, x1, y1 = b["box"]
            sub = a[y0:y1, x0:x1, :3]
            sm = m[y0:y1, x0:x1]
            vals = sub[~sm]
            cor = [int(np.median(vals[:, c])) for c in range(3)]
            a[..., 0:3][m] = cor
            a[..., 3][m] = 255
            if verbose:
                print("   (auto cor=%s)" % (cor,))
        else:
            a[..., 0:3][m] = b["bg_color"]
            a[..., 3][m] = 255
        w, h = escrever(a, b["txt"], b["box"], b["size"], b["fill"],
                        b.get("align", "center"), b.get("spacing", 0.22), b.get("sw", 0))
        if verbose:
            print("   %-28s apagou=%-6d escreveu %dx%d" % (b["txt"].split("\n")[0][:28], n, w, h))
    stem = "resources__%d" % pid
    im.save(os.path.join(PREV, stem + "_before.png"))
    Image.fromarray(a, "RGBA").save(os.path.join(PREV, stem + "_after.png"))
    return a


if __name__ == "__main__":
    pids = [int(x) for x in sys.argv[1:]] or sorted(SPECS)
    for pid in pids:
        print("=== pid %d %s" % (pid, SPECS[pid]["nome"]))
        build(pid)
    print("ok")
