"""Redesenho das placas do mapa (texto branco sobre placa de cor plana).

Cada placa: pinta os glifos brancos com a cor da placa (preserva a placa) e
escreve o texto em ingles no mesmo centro/tamanho. A faixa branca do letreiro
"成人用品店" tem texto vermelho -> pinta de branco e escreve de vermelho.

Grava texstage/preview/resources__300_{before,after}.png para o install_list.py.
Uso: py -3.14 map_build.py
"""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

WT = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"
CUR = os.path.join(WT, "_scan_cur")
PREV = os.path.join(WT, "texstage", "preview")
FONT = r"C:\Windows\Fonts\YuGothB.ttc"

# placa: bbox da face colorida (medido por componente de cor)
PLACAS = [
    # (bbox da face, cor da placa, texto, cor do texto, box do texto ou None, inset)
    ((1140, 136, 1357, 216), (219, 54, 44), "Adult Shop", (255, 255, 255), None, 3),
    ((518, 447, 736, 520), (0, 79, 170), "Electronics", (255, 255, 255), None, 3),
    ((791, 447, 1009, 520), (150, 89, 43), "Bookstore", (255, 255, 255), None, 3),
    ((244, 810, 463, 883), (68, 166, 54), "Supermarket", (255, 255, 255), None, 3),
    # farmacia: inset 0 para apagar a cruz branca inteira (sem sobra no topo)
    ((518, 810, 736, 883), (2, 156, 106), "Pharmacy", (255, 255, 255), None, 0),
]
# faixa branca do letreiro (texto vermelho sobre branco)
FAIXA = ((1146, 214, 1352, 246), (231, 232, 231), (219, 54, 44), "DVD Books Costumes Toys")
# placa verde estreita (vertical): apenas limpa (sem texto legivel nesse tamanho)
VERTICAL = (520, 950, 549, 1026)


def componentes(rgb, cor, tol=8):
    m = np.abs(rgb - np.array(cor)).max(axis=2) <= tol
    l, n = ndimage.label(m, structure=np.ones((3, 3)))
    out = []
    for i in range(1, n + 1):
        mm = l == i
        ar = int(mm.sum())
        if ar < 3000:
            continue
        ys, xs = np.nonzero(mm)
        out.append(((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1), ar))
    out.sort(key=lambda t: -t[1])
    return out


def texto_bbox(a, box, cor_txt, inset=3):
    """bbox dos pixels do texto dentro da placa (inset 3 px)"""
    x0, y0, x1, y1 = box
    sub = a[y0 + inset:y1 - inset, x0 + inset:x1 - inset, :3].astype(np.int16)
    if cor_txt == "branco":
        m = sub.min(axis=2) > 200
    else:
        m = np.abs(sub - np.array(cor_txt)).max(axis=2) <= 30
    ys, xs = np.nonzero(m)
    if not len(ys):
        return None
    return (int(xs.min()) + x0 + inset, int(ys.min()) + y0 + inset,
            int(xs.max()) + 1 + x0 + inset, int(ys.max()) + 1 + y0 + inset)


def apagar_texto(a, box, cor_txt, cor_fundo, grow=3, inset=3):
    x0, y0, x1, y1 = box
    sub = a[y0 + inset:y1 - inset, x0 + inset:x1 - inset]
    s = sub[..., :3].astype(np.int16)
    if cor_txt == "branco":
        m = s.min(axis=2) > 200
    else:
        m = np.abs(s - np.array(cor_txt)).max(axis=2) <= 30
    m = ndimage.binary_dilation(m, iterations=grow)
    sub[..., :3][m] = cor_fundo
    sub[..., 3][m] = 255
    return int(m.sum())


def escrever_ajustado(a, txt, cx, cy, maxw, maxh, cor):
    size = int(maxh)
    while size > 8:
        f = ImageFont.truetype(FONT, size)
        d = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
        bb = d.textbbox((0, 0), txt, font=f)
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        if w <= maxw and h <= maxh:
            break
        size -= 1
    img = Image.fromarray(a, "RGBA")
    d = ImageDraw.Draw(img)
    d.text((cx - w / 2 - bb[0], cy - h / 2 - bb[1]), txt, font=f,
           fill=tuple(cor) + (255,))
    a[...] = np.asarray(img)
    return size, w, h


def main():
    im = Image.open(os.path.join(CUR, "cur_300.png")).convert("RGBA")
    a = np.asarray(im).copy()
    rgb = a[..., :3].astype(np.int16)

    for box, cor, txt, cor_txt, tbox, ins in PLACAS:
        comps = componentes(rgb, cor)
        # acha o componente que contem o box (tolerancia 10)
        achou = [c for c, ar in comps if all(abs(c[i] - box[i]) <= 10 for i in range(4))]
        face = achou[0] if achou else box
        area_txt = tbox or face
        tb = texto_bbox(a, area_txt, "branco", ins)
        n = apagar_texto(a, area_txt, "branco", cor, inset=ins)
        cx, cy = (tb[0] + tb[2]) / 2, (tb[1] + tb[3]) / 2
        maxw = (area_txt[2] - area_txt[0]) - 10
        maxh = (area_txt[3] - area_txt[1]) * 0.68
        size, w, h = escrever_ajustado(a, txt, cx, cy, maxw, maxh, cor_txt)
        print("   %-14s face=%-22s apagou=%-6d size=%-3d %dx%d" % (txt, str(face), n, size, w, h))

    # faixa branca com texto vermelho
    box, fundo, cor_txt, txt = FAIXA
    tb = texto_bbox(a, box, cor_txt)
    n = apagar_texto(a, box, cor_txt, fundo)
    cx, cy = (tb[0] + tb[2]) / 2, (tb[1] + tb[3]) / 2
    size, w, h = escrever_ajustado(a, txt, cx, cy, (box[2] - box[0]) - 12,
                                  (box[3] - box[1]) * 0.72, cor_txt)
    print("   %-14s face=%-22s apagou=%-6d size=%-3d %dx%d" % ("faixa", str(box), n, size, w, h))

    # placa vertical estreita: "Rx" girado (nao cabe palavra inteira nesse tamanho)
    x0, y0, x1, y1 = VERTICAL
    a[y0:y1, x0:x1, :3] = (2, 156, 106)
    a[y0:y1, x0:x1, 3] = 255
    f = ImageFont.truetype(FONT, min(x1 - x0, 22))
    tmp = Image.new("RGBA", (60, 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    bb = d.textbbox((0, 0), "Rx", font=f)
    d.text((30 - (bb[2] - bb[0]) / 2 - bb[0], 20 - (bb[3] - bb[1]) / 2 - bb[1]), "Rx",
           font=f, fill=(255, 255, 255, 255))
    tmp = tmp.rotate(90, expand=True)
    img = Image.fromarray(a, "RGBA")
    px = x0 + (x1 - x0 - tmp.width) // 2
    py = y0 + (y1 - y0 - tmp.height) // 2
    img.alpha_composite(tmp, (px, py))
    a[...] = np.asarray(img)
    print("   vertical limpo %s + Rx girado" % (VERTICAL,))

    stem = "resources__300"
    im.save(os.path.join(PREV, stem + "_before.png"))
    Image.fromarray(a, "RGBA").save(os.path.join(PREV, stem + "_after.png"))
    print("ok")


if __name__ == "__main__":
    main()
