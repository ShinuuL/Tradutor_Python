"""Dump de textura de qualquer .assets: py -3.14 dump_pid.py sharedassets0.assets 18 32"""
import os, sys, gc
import UnityPy
from PIL import Image

GAME = r"D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-"
DATA = os.path.join(GAME, "V_ikusei_Data")
WT = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"
OUT = os.path.join(WT, "_scan_cur")
fn = sys.argv[1]
pids = [int(x) for x in sys.argv[2:]]
env = UnityPy.load(os.path.join(DATA, fn))
objs = {o.path_id: o for o in env.objects if o.type.name == "Texture2D"}
for pid in pids:
    o = objs[pid]
    tt = o.read_typetree()
    img = o.read().image.convert("RGBA")
    p = os.path.join(OUT, "cur_%s_%d.png" % (fn.split(".")[0], pid))
    img.save(p)
    print("%s:%d %-22s %s -> %s" % (fn, pid, tt["m_Name"], img.size, p))
del objs, env
gc.collect()
