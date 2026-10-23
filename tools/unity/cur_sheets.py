"""Contact sheet do estado ATUAL de todas as texturas (thumbnails rotulados).

Processa uma textura por vez (memoria baixa). Texturas enormes (> 20 Mpx) sao
apenas listadas, sem thumb (nao tem texto de UI; sao ilustracao/atlas).
Saida: _scan_cur/sheett_XX.png  (60 por folha)
"""
import os, json, gc, sys, time
import UnityPy
from PIL import Image, ImageDraw, ImageFont

GAME = r"D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-"
DATA = os.path.join(GAME, "V_ikusei_Data")
WT = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"
OUT = os.path.join(WT, "_scan_cur")
os.makedirs(OUT, exist_ok=True)
FONT = ImageFont.truetype(r"C:\Windows\Fonts\YuGothB.ttc", 13)

all_tex = json.load(open(os.path.join(WT, "tex_all.json"), encoding="utf-8"))
by_file = {}
for t in all_tex:
    by_file.setdefault(t["file"], []).append(t)

CAP = 20 * 1000 * 1000
TW, TH = 190, 140
COLS, ROWS = 6, 5
per = COLS * ROWS
tiles, grandes = [], []

t0 = time.time()
for fn, itens in by_file.items():
    p = os.path.join(DATA, fn)
    if not os.path.exists(p):
        print("falta", fn); continue
    env = UnityPy.load(p)
    objs = {}
    for o in env.objects:
        if o.type.name == "Texture2D":
            objs[o.path_id] = o
    for t in itens:
        pid = t["path_id"]
        key = "%s:%d" % (fn, pid)
        if t["w"] * t["h"] > CAP:
            grandes.append(key)
            continue
        o = objs.get(pid)
        if o is None:
            print("  sem objeto:", key); continue
        try:
            im = o.read().image.convert("RGBA")
        except Exception as e:
            print("  erro %s: %r" % (key, e)); continue
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        del im
        sc = min(TW / bg.width, TH / bg.height)
        th = bg.convert("RGB").resize((max(1, int(bg.width * sc)), max(1, int(bg.height * sc))), Image.BOX)
        tiles.append((key, t["name"], t["w"], t["h"], th))
        print("%-4d %-28s %dx%d" % (len(tiles), key, t["w"], t["h"]), flush=True)
    del objs, env
    gc.collect()

print("thumbnails:", len(tiles), " grandes(>20Mpx) ignoradas:", len(grandes))
json.dump(grandes, open(os.path.join(WT, "texstage", "grandes.json"), "w"), indent=1)

nfolhas = (len(tiles) + per - 1) // per
for f in range(nfolhas):
    sheet = Image.new("RGB", (COLS * (TW + 8), ROWS * (TH + 26)), (35, 35, 35))
    d = ImageDraw.Draw(sheet)
    for i, (key, nome, w, h, th) in enumerate(tiles[f * per:(f + 1) * per]):
        x = (i % COLS) * (TW + 8) + 4
        y = (i // COLS) * (TH + 26) + 18
        sheet.paste(th, (x, y))
        d.text((x, y - 16), "%s %s" % (key.replace("resources.assets", "res").replace(".assets", ""), nome[:14]),
               fill=(255, 255, 120), font=FONT)
    out = os.path.join(OUT, "sheett_%02d.png" % f)
    sheet.save(out)
    print("folha", out, sheet.size)
print("tempo %.1f s" % (time.time() - t0))
