"""Quais texturas sao REFERENCIADAS por algum Sprite (ou seja, podem aparecer no jogo)?

Le cada .assets, coleta os Sprite e resolve m_RD.texture (PPtr no mesmo arquivo).
Saida: texstage/referencias.json  {key: n_sprites}
"""
import os, json, gc
import UnityPy

GAME = r"D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-"
DATA = os.path.join(GAME, "V_ikusei_Data")
WT = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"

ref = {}
sizes = {}
for fn in sorted(os.listdir(DATA)):
    if not (fn.endswith(".assets") or fn.startswith("level")):
        continue
    p = os.path.join(DATA, fn)
    if not os.path.isfile(p) or os.path.getsize(p) > 300 * 1024 * 1024:
        continue
    try:
        env = UnityPy.load(p)
    except Exception as e:
        print("  %-28s ERRO %r" % (fn, e)); continue
    nsp = 0
    try:
        for o in env.objects:
            if o.type.name != "Sprite":
                continue
            try:
                tt = o.read_typetree()
            except Exception:
                continue
            tex = (tt.get("m_RD") or {}).get("texture") or {}
            pid = tex.get("m_PathID")
            if not pid:
                continue
            k = "%s:%d" % (fn, pid)
            ref[k] = ref.get(k, 0) + 1
            nsp += 1
    finally:
        del env
        gc.collect()
    print("  %-28s sprites=%d" % (fn, nsp))

all_tex = json.load(open(os.path.join(WT, "tex_all.json"), encoding="utf-8"))
sem = []
for t in all_tex:
    k = "%s:%d" % (t["file"], t["path_id"])
    n = ref.get(k, 0)
    t["sprites"] = n
    if n == 0:
        sem.append(k)
print()
print("texturas=%d  referenciadas=%d  sem sprite=%d" % (len(all_tex), len(all_tex) - len(sem), len(sem)))
json.dump({"ref": ref, "sem_sprite": sem}, open(os.path.join(WT, "texstage", "referencias.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("sem sprite (primeiras 40):", sem[:40])
