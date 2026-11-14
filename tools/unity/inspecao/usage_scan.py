"""Sonda de USO: a textura tem Sprite, e esse Sprite e' referenciado por algum
objeto (Image/prefab/cena) em algum arquivo?

Heuristica: procura os bytes do path_id do Sprite (LE 8 bytes e LE 4 bytes) em
todos os .assets do jogo. Sem nenhuma ocorrencia => textura orfa (mockup de
design que nao entra no jogo).

Uso: py -3.14 usage_scan.py 27 213 233 ...
"""
import os, sys, struct, json, glob
import UnityPy

GAME = r"D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-"
DATA = os.path.join(GAME, "V_ikusei_Data")
WT = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"

pids = [int(x) for x in sys.argv[1:]]

# 1) textura -> sprites (dentro de resources.assets)
env = UnityPy.load(os.path.join(DATA, "resources.assets"))
tex2sprite = {}
sprites = {}
for o in env.objects:
    if o.type.name == "Sprite":
        try:
            tt = o.read_typetree()
        except Exception:
            continue
        rd = tt.get("m_RD") or {}
        tex = rd.get("texture") or {}
        tp = tex.get("m_PathID")
        if tp is not None:
            tex2sprite.setdefault(tp, []).append(o.path_id)
        sprites[o.path_id] = tt.get("m_Name")
del env

# 2) arquivos a varrer
arquivos = sorted(os.path.join(DATA, f) for f in os.listdir(DATA) if f.endswith(".assets"))
print("arquivos: %d" % len(arquivos))

blobs = {}
for p in arquivos:
    blobs[os.path.basename(p)] = open(p, "rb").read()

for pid in pids:
    sp = tex2sprite.get(pid, [])
    if not sp:
        print("pid %-4d SEM SPRITE (nao usado como Sprite)" % pid)
        continue
    hits = []
    for sid in sp:
        pats = [struct.pack("<q", sid), struct.pack("<i", sid & 0xFFFFFFFF)]
        for fn, b in blobs.items():
            n = 0
            for pat in pats:
                n += b.count(pat)
            if n:
                hits.append((sid, sprites.get(sid), fn, n))
    if hits:
        for sid, nm, fn, n in hits[:6]:
            print("pid %-4d sprite=%-10s (%s) ref em %-24s x%d" % (pid, sid, nm, fn, n))
    else:
        print("pid %-4d sprites=%s SEM REFERENCIA (orfao)" % (pid, sp))
