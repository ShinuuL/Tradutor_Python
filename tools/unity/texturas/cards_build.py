"""Redesenho dos cards de live (texturas so-texto com fundo transparente).

Cada card e' descrito por um spec:
  - 'erase': apaga COMPONENTES de tinta (mascara exata, nao o bbox) -> preserva
             o que estiver por baixo (ex.: as palavras em ingles)
  - 'paint': pinta os glifos brancos de uma cor (para o card cujo texto esta
             sobre uma mancha colorida que deve ser mantida)
  - 'text':  escreve o texto em ingles

Grava texstage/preview/resources__<pid>_{before,after}.png para o install_list.py.
Uso: py -3.14 cards_build.py [pid ...]
"""
import os, sys, json
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from scipy import ndimage

WT = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"
CUR = os.path.join(WT, "_scan_cur")
PREV = os.path.join(WT, "texstage", "preview")
FONT = r"C:\Windows\Fonts\YuGothB.ttc"

# ---------------------------------------------------------------- componentes
def componentes(a, min_area=3000):
    ink = a[..., 3] > 25
    cl = ndimage.binary_closing(ink, np.ones((9, 9)))
    lab, n = ndimage.label(cl, structure=np.ones((3, 3)))
    out = []
    for i in range(1, n + 1):
        m = lab == i
        ar = int(m.sum())
        if ar < min_area:
            continue
        ys, xs = np.nonzero(m)
        out.append(dict(mask=m, area=ar,
                        bbox=(int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1),
                        cor=[int(np.median(a[..., c][m])) for c in range(3)]))
    out.sort(key=lambda d: -d["area"])
    return out


def sel(comps, bbox, tol=12):
    """acha o componente cujo bbox bate (com tolerancia)"""
    for c in comps:
        if all(abs(c["bbox"][i] - bbox[i]) <= tol for i in range(4)):
            return c
    raise KeyError("componente nao achado: %s (disponiveis: %s)" % (bbox, [c["bbox"] for c in comps]))


def apagar(a, comps_sel, grow=3):
    m = np.zeros(a.shape[:2], bool)
    for c in comps_sel:
        m |= c["mask"]
    m = ndimage.binary_dilation(m, iterations=grow)
    a[..., 3][m] = 0
    a[..., 0:3][m] = 0
    return int(m.sum())


def pintar_branco(a, comp, cor, thr=200, grow=4):
    """pinta de 'cor' os glifos brancos dentro do componente (mantem a mancha)"""
    inside = ndimage.binary_erosion(comp["mask"], iterations=2)
    m = inside & (a[..., :3].min(axis=2) > thr) & (a[..., 3] > 25)
    m = ndimage.binary_dilation(m, iterations=grow) & inside
    a[..., 0:3][m] = cor
    return int(m.sum())


def preencher_plano(a, comp, thr=170, grow=8, margem=14):
    """preenche glifo+AA com a cor mediana do miolo da mancha (fora do texto)"""
    inside = ndimage.binary_erosion(comp["mask"], iterations=2)
    gl = inside & (a[..., :3].min(axis=2) > thr) & (a[..., 3] > 25)
    gl = ndimage.binary_dilation(gl, iterations=grow) & inside
    outer = inside & ~ndimage.binary_dilation(gl, iterations=margem)
    cor = [int(np.median(a[..., c][outer])) for c in range(3)]
    a[..., 0:3][gl] = cor
    a[..., 3][gl] = 255
    return int(gl.sum()), cor


def preencher_por_blur(a, comp, thr=200, grow=4, sigma=14):
    """preenche os glifos brancos com o fundo suavizado (preserva gradiente/mancha)"""
    inside = ndimage.binary_erosion(comp["mask"], iterations=2)
    gl = inside & (a[..., :3].min(axis=2) > thr) & (a[..., 3] > 25)
    gl = ndimage.binary_dilation(gl, iterations=grow) & inside
    valid = (inside & ~gl).astype(np.float32)
    img = a[..., :3].astype(np.float32)
    den = ndimage.gaussian_filter(valid, sigma)
    den[den < 1e-3] = 1e-3
    for c in range(3):
        num = ndimage.gaussian_filter(img[..., c] * valid, sigma)
        a[..., c][gl] = np.clip((num / den)[gl], 0, 255).astype(np.uint8)
    a[..., 3][gl] = 255
    return int(gl.sum())


def escrever(a, txt, cx, cy, size, fill, stroke=None, sw=0, maxw=None):
    f = ImageFont.truetype(FONT, size)
    img = Image.fromarray(a, "RGBA")
    d = ImageDraw.Draw(img)
    lines = txt.split("\n")
    bb = d.multiline_textbbox((0, 0), txt, font=f, spacing=int(size * 0.12),
                              stroke_width=sw, align="center")
    w, h = bb[2] - bb[0], bb[3] - bb[1]
    d.multiline_text((cx - w / 2 - bb[0], cy - h / 2 - bb[1]), txt, font=f,
                     fill=tuple(fill) + (255,), spacing=int(size * 0.12),
                     stroke_width=sw, stroke_fill=(tuple(stroke) + (255,)) if sw else None,
                     align="center")
    a[...] = np.asarray(img)
    return (w, h)


def escrever_glow(a, txt, cx, cy, size, fill, glow, sigma=20, sw=18):
    """texto com glow: apaga nada, desenha halo borrado + texto por cima"""
    img = Image.fromarray(a, "RGBA")
    f = ImageFont.truetype(FONT, size)
    layer = Image.new("L", img.size, 0)
    d = ImageDraw.Draw(layer)
    bb = d.multiline_textbbox((0, 0), txt, font=f, align="center",
                              stroke_width=sw)
    w, h = bb[2] - bb[0], bb[3] - bb[1]
    d.multiline_text((cx - w / 2 - bb[0], cy - h / 2 - bb[1]), txt, font=f,
                     fill=255, align="center", stroke_width=sw, stroke_fill=255)
    layer = layer.filter(ImageFilter.GaussianBlur(sigma))
    halo = Image.new("RGBA", img.size, tuple(glow) + (0,))
    halo.putalpha(layer)
    img.alpha_composite(halo)
    d2 = ImageDraw.Draw(img)
    bb2 = d2.multiline_textbbox((0, 0), txt, font=f, align="center")
    w2, h2 = bb2[2] - bb2[0], bb2[3] - bb2[1]
    d2.multiline_text((cx - w2 / 2 - bb2[0], cy - h2 / 2 - bb2[1]), txt, font=f,
                      fill=tuple(fill) + (255,), align="center")
    a[...] = np.asarray(img)
    return (w2, h2)


# ---------------------------------------------------------------------- specs
SPECS = {
    # 28 A文字: mantem a faixa "Debut Stream", apaga o 初配信 rosa
    28: dict(nome="A文字", ops=[
        dict(op="erase", bbox=(22, 254, 1159, 719)),
    ]),
    # 296 S文字: mantem First/Live/Stream, apaga o bloco 初配信 grande
    296: dict(nome="S文字", ops=[
        dict(op="erase", bbox=(4, 4, 1101, 1149)),
    ]),
    # 307 B文字: mantem "FreeTalk", apaga 雑談 (dois kanji)
    307: dict(nome="B文字", ops=[
        dict(op="erase", bbox=(31, 29, 391, 375)),
        dict(op="erase", bbox=(411, 31, 770, 375)),
    ]),
    # 27 B文字: mancha ciano + 初配信 branco -> pinta de ciano e escreve
    27: dict(nome="B文字", ops=[
        dict(op="clear_box", bbox=(0, 270, 1240, 820)),
        dict(op="text_glow", txt="Debut Stream", cx=610, cy=545, size=150,
             fill=[255, 255, 255], glow=[83, 229, 242], sigma=22, sw=16),
    ]),
    # 83 C文字: 初配信 azul 3D
    83: dict(nome="C文字", ops=[
        dict(op="erase", bbox=(68, 263, 1204, 885)),
        dict(op="text", txt="Debut Stream", cx=636, cy=574, size=150,
             fill=[35, 205, 244], stroke=[18, 92, 150], sw=10),
    ]),
    # 104 A文字: 雑談 vertical na direita -> duas linhas
    104: dict(nome="A文字", ops=[
        dict(op="erase", bbox=(1379, 4, 2036, 1149)),
        dict(op="text", txt="Free\nTalk", cx=1708, cy=577, size=170,
             fill=[255, 255, 255], stroke=[53, 134, 254], sw=8),
    ]),
    # 54 C文字: 雑 ... 談 espacados -> "Free" e "Talk" nas mesmas caixas
    54: dict(nome="C文字", ops=[
        dict(op="erase", bbox=(138, 335, 625, 818)),
        dict(op="erase", bbox=(1402, 336, 1887, 818)),
        dict(op="erase", bbox=(1425, 355, 1585, 414)),
        dict(op="text", txt="Free", cx=381, cy=577, size=200,
             fill=[102, 179, 240], stroke=[255, 255, 255], sw=10),
        dict(op="text", txt="Talk", cx=1644, cy=577, size=200,
             fill=[102, 179, 240], stroke=[255, 255, 255], sw=10),
    ]),
}


def build(pid, verbose=True):
    spec = SPECS[pid]
    src = os.path.join(CUR, "cur_%d.png" % pid)
    im = Image.open(src).convert("RGBA")
    a = np.asarray(im).copy()
    comps = componentes(a)
    for o in spec["ops"]:
        if o["op"] == "erase":
            c = sel(comps, tuple(o["bbox"]))
            n = apagar(a, [c])
            if verbose:
                print("   erase %-24s %d px" % (str(o["bbox"]), n))
        elif o["op"] == "clear_box":
            x0, y0, x1, y1 = o["bbox"]
            sub = a[y0:y1, x0:x1]
            m = sub[..., 3] > o.get("amin", 2)
            sub[..., 3][m] = 0
            sub[..., 0:3][m] = 0
            if verbose:
                print("   clear %-24s %d px" % (str(o["bbox"]), int(m.sum())))
        elif o["op"] == "paint":
            c = sel(comps, tuple(o["bbox"]))
            n = pintar_branco(a, c, o["cor"])
            if verbose:
                print("   paint %-24s %d px cor=%s" % (str(o["bbox"]), n, o["cor"]))
        elif o["op"] == "blur":
            c = sel(comps, tuple(o["bbox"]))
            n = preencher_por_blur(a, c)
            if verbose:
                print("   blur  %-24s %d px" % (str(o["bbox"]), n))
        elif o["op"] == "paintflat":
            c = sel(comps, tuple(o["bbox"]))
            n, cor = preencher_plano(a, c)
            if verbose:
                print("   flat  %-24s %d px cor=%s" % (str(o["bbox"]), n, cor))
        elif o["op"] == "text":
            wh = escrever(a, o["txt"], o["cx"], o["cy"], o["size"], o["fill"],
                          o.get("stroke"), o.get("sw", 0))
            if verbose:
                print("   text  %-24s %dx%d" % (o["txt"].replace("\n", "/"), wh[0], wh[1]))
        elif o["op"] == "text_glow":
            wh = escrever_glow(a, o["txt"], o["cx"], o["cy"], o["size"], o["fill"],
                               o["glow"], o.get("sigma", 20), o.get("sw", 18))
            if verbose:
                print("   glow  %-24s %dx%d" % (o["txt"].replace("\n", "/"), wh[0], wh[1]))
    after = Image.fromarray(a, "RGBA")
    stem = "resources__%d" % pid
    im.save(os.path.join(PREV, stem + "_before.png"))
    after.save(os.path.join(PREV, stem + "_after.png"))
    return after


if __name__ == "__main__":
    pids = [int(x) for x in sys.argv[1:]] or sorted(SPECS)
    for pid in pids:
        print("=== pid %d %s" % (pid, SPECS[pid]["nome"]))
        build(pid)
    print("ok")
