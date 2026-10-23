"""Dump do estado ATUAL das texturas candidatas + montagem rotulada para inspecao."""
import os, sys, gc
import UnityPy
from PIL import Image, ImageDraw

GAME = r"D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-"
DATA = os.path.join(GAME, "V_ikusei_Data")
WT = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"
OUT = os.path.join(WT, "_scan_cur")
os.makedirs(OUT, exist_ok=True)

PIDS = [int(x) for x in sys.argv[1:]] or [164, 182, 192, 197, 211, 155, 225, 335, 288]
MAXW = 760

env = UnityPy.load(os.path.join(DATA, "resources.assets"))
objs = {o.path_id: o for o in env.objects if o.type.name == "Texture2D"}
tiles = []
for pid in PIDS:
    obj = objs[pid]
    tt = obj.read_typetree()
    img = obj.read().image.convert("RGBA")
    p = os.path.join(OUT, "cur_%d.png" % pid)
    img.save(p)
    sc = min(1.0, MAXW / img.width)
    th = img.resize((max(1, int(img.width * sc)), max(1, int(img.height * sc))), Image.LANCZOS)
    tiles.append((pid, tt["m_Name"], img.size, th))
    print("pid %-4d %-24s %s -> %s" % (pid, tt["m_Name"], img.size, p))
del objs, env
gc.collect()

cols = 2
pad = 26
cw = max(t[3].width for t in tiles) + 8
ch = max(t[3].height for t in tiles) + pad + 8
rows = (len(tiles) + cols - 1) // cols
sheet = Image.new("RGB", (cols * cw, rows * ch), (40, 40, 40))
d = ImageDraw.Draw(sheet)
for i, (pid, nome, size, th) in enumerate(tiles):
    x = (i % cols) * cw + 4
    y = (i // cols) * ch + pad
    sheet.paste(th.convert("RGB"), (x, y))
    d.text((x, y - pad + 6), "p%d  %s  %dx%d" % (pid, nome, size[0], size[1]), fill=(255, 255, 120))
out = os.path.join(OUT, "_sheet_%s.png" % "_".join(str(p) for p in PIDS[:4]))
sheet.save(out)
print("sheet:", sheet.size, out)
