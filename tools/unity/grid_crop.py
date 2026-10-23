"""Recorte com grade de coordenadas: py -3.14 grid_crop.py <png> x0 y0 x1 y1 [escala] [passo]"""
import os, sys
from PIL import Image, ImageDraw, ImageFont

src, x0, y0, x1, y1 = sys.argv[1], *[int(v) for v in sys.argv[2:6]]
sc = float(sys.argv[6]) if len(sys.argv) > 6 else 2.0
step = int(sys.argv[7]) if len(sys.argv) > 7 else 50
im = Image.open(src).convert("RGBA")
bg = Image.new("RGBA", im.size, (30, 30, 30, 255))
bg.alpha_composite(im)
c = bg.crop((x0, y0, x1, y1)).convert("RGB")
c = c.resize((int(c.width * sc), int(c.height * sc)), Image.LANCZOS)
d = ImageDraw.Draw(c)
f = ImageFont.truetype(r"C:\Windows\Fonts\consola.ttf", 12)
for gx in range(x0 - x0 % step, x1 + 1, step):
    px = int((gx - x0) * sc)
    d.line([(px, 0), (px, c.height)], fill=(0, 255, 0), width=1)
    d.text((px + 2, 1), str(gx), fill=(0, 255, 0), font=f)
for gy in range(y0 - y0 % step, y1 + 1, step):
    py = int((gy - y0) * sc)
    d.line([(0, py), (c.width, py)], fill=(0, 255, 0), width=1)
    d.text((1, py + 1), str(gy), fill=(0, 255, 0), font=f)
out = os.path.join(os.path.dirname(src), "_grid_%s_%d_%d.png" % (os.path.basename(src).split('.')[0], x0, y0))
c.save(out)
print(c.size, out)
