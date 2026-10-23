"""Instala as 4 texturas de ABA (2048x1071) no resources.assets / resources.assets.resS.

- 149 / 117 / 248 : RGBA32 inline no proprio .assets -> escrita por offset absoluto
- 72 (実績解放)   : RGBA32 com m_StreamData -> escrita dentro de resources.assets.resS

Backup/rollback: os PNG originais ficam em texstage/preview/resources__<pid>_before.png
(byte-exatos: o bloco e' o PNG com flip vertical). O md5 do bloco original e do novo
fica registrado em texstage/tabs_install.json.

Uso: py -3.14 install_tabs.py [--check | --apply | --verify]
"""
import os, sys, json, gc, hashlib
import numpy as np
import UnityPy
from PIL import Image

GAME = r"D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-"
DATA = os.path.join(GAME, "V_ikusei_Data")
WT = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"
PREV = os.path.join(WT, "texstage", "preview")
REG = os.path.join(WT, "texstage", "tabs_install.json")

KEYS = [(149, "Skill Tree"), (117, "Gallery"), (248, "Status"), (72, "Achievements")]
RES_ASSETS = os.path.join(DATA, "resources.assets")
RES_S = os.path.join(DATA, "resources.assets.resS")


def block(png):
    im = Image.open(png).convert("RGBA")
    return im.transpose(Image.FLIP_TOP_BOTTOM).tobytes(), im.size


def md5b(b):
    return hashlib.md5(b).hexdigest().upper()


def plano():
    env = UnityPy.load(RES_ASSETS)
    objs = {o.path_id: o for o in env.objects if o.type.name == "Texture2D"}
    recs = []
    for pid, lab in KEYS:
        obj = objs[pid]
        tt = obj.read_typetree()
        w, h = tt["m_Width"], tt["m_Height"]
        sd = tt.get("m_StreamData") or {}
        src, size = block(os.path.join(PREV, "resources__%d_before.png" % pid))
        dst, size2 = block(os.path.join(PREV, "resources__%d_after.png" % pid))
        assert size == size2 == (w, h), (size, size2, w, h)
        assert len(src) == w * h * 4 and len(dst) == w * h * 4
        r = dict(pid=pid, label=lab, w=w, h=h, block_len=len(src),
                 md5_orig=md5b(src), md5_novo=md5b(dst),
                 stream=bool(sd.get("path")), path=sd.get("path", ""),
                 soff=int(sd.get("offset", 0)), ssize=int(sd.get("size", 0)))
        if r["stream"]:
            with open(RES_S, "rb") as f:
                f.seek(r["soff"])
                cur = f.read(r["block_len"])
            r["arquivo"] = os.path.basename(RES_S)
            r["abs_offset"] = r["soff"]
            r["match_soff"] = (cur == src)
            if cur != src:
                i = cur.find(src)
                r["match_soff"] = bool(i == 0)
                r["_hint"] = "conteudo em soff difere do PNG before"
        else:
            raw = obj.get_raw_data()
            i = raw.find(src)
            r["arquivo"] = os.path.basename(RES_ASSETS)
            r["abs_offset"] = obj.byte_start + i if i >= 0 else None
            r["raw_off"] = i
            r["unico"] = (i >= 0 and raw.find(src, i + 1) < 0)
        recs.append(r)
    del objs, env
    gc.collect()
    return recs


def aplicar(recs):
    for arq in sorted({r["arquivo"] for r in recs}):
        rs = [r for r in recs if r["arquivo"] == arq]
        p = os.path.join(DATA, arq)
        print("  %s: %d blocos" % (arq, len(rs)))
        with open(p, "r+b") as f:
            for r in rs:
                novo, _ = block(os.path.join(PREV, "resources__%d_after.png" % r["pid"]))
                f.seek(r["abs_offset"])
                atual = f.read(r["block_len"])
                if atual == novo:
                    print("     %-14s ja identico" % r["label"])
                    continue
                if md5b(atual) != r["md5_orig"]:
                    print("     %-14s ABORTA: conteudo atual != bloco original (%s)"
                          % (r["label"], md5b(atual)[:12]))
                    continue
                f.seek(r["abs_offset"])
                f.write(novo)
                f.flush()
                f.seek(r["abs_offset"])
                back = f.read(r["block_len"])
                print("     %-14s off=%-10d %s" % (r["label"], r["abs_offset"],
                                                   "OK" if back == novo else "FALHOU"))


def verificar(recs):
    env = UnityPy.load(RES_ASSETS)
    objs = {o.path_id: o for o in env.objects if o.type.name == "Texture2D"}
    ok = 0
    for r in recs:
        pid = r["pid"]
        img = objs[pid].read().image.convert("RGBA")
        esperado = Image.open(os.path.join(PREV, "resources__%d_after.png" % pid)).convert("RGBA")
        igual = img.tobytes() == esperado.tobytes()
        md5_disco = None
        with open(os.path.join(DATA, r["arquivo"]), "rb") as f:
            f.seek(r["abs_offset"])
            blob = f.read(r["block_len"])
        md5_disco = md5b(blob)
        cru = (md5_disco == r["md5_novo"])
        print("     %-14s decoded=%s raw=%s (%s)" % (r["label"], igual, cru, md5_disco[:12]))
        if igual and cru:
            ok += 1
    del objs, env
    gc.collect()
    print("  verify: %d/%d" % (ok, len(recs)))


if __name__ == "__main__":
    modo = sys.argv[1] if len(sys.argv) > 1 else "--check"
    if modo == "--apply":
        recs = json.load(open(REG, encoding="utf-8"))
        print("=== apply ===")
        aplicar(recs)
        print("=== verify ===")
        # ATENCAO: verificar com o registro carregado ANTES do apply (apos aplicar,
        # o bloco original nao existe mais no arquivo, entao plano() nao acha offset)
        verificar(recs)
    elif modo == "--verify":
        verificar(json.load(open(REG, encoding="utf-8")))
    else:
        recs = plano()
        for r in recs:
            print(json.dumps(r, ensure_ascii=False))
        if all(r.get("abs_offset") is not None and r.get("unico", r.get("match_soff")) for r in recs):
            json.dump(recs, open(REG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            print("registro salvo em", REG)
        else:
            print("ATENCAO: offsets nao localizados (ja instalado?); registro NAO foi sobrescrito")
