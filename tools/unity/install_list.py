"""Instalador GENERICO de texturas ja redesenhadas (texstage/preview/<key>_after.png).

Uso:
  py -3.14 install_list.py --check  sharedassets0.assets:18 sharedassets0.assets:32
  py -3.14 install_list.py --apply  sharedassets0.assets:18 ...
  py -3.14 install_list.py --verify sharedassets0.assets:18 ...

- inline (sem m_StreamData): escreve no proprio .assets, no offset do bloco original
- streamed (m_StreamData): escreve dentro do .resS no offset declarado
- SEMPRE confere que o conteudo atual == bloco original antes de escrever
- registra em texstage/install_registry.json (offset, md5 orig/novo)
- verify = re-decodifica via UnityPy E confere md5 do bloco cru no disco
"""
import os, sys, json, gc, hashlib
import UnityPy
from PIL import Image

GAME = r"D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-"
DATA = os.path.join(GAME, "V_ikusei_Data")
WT = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"
PREV = os.path.join(WT, "texstage", "preview")
REG = os.path.join(WT, "texstage", "install_registry.json")


def stem(key):
    return key.replace(".assets", "").replace(":", "__")


def block(png):
    im = Image.open(png).convert("RGBA")
    return im.transpose(Image.FLIP_TOP_BOTTOM).tobytes(), im.size


def md5b(b):
    return hashlib.md5(b).hexdigest().upper()


def md5f(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 22), b""):
            h.update(c)
    return h.hexdigest().upper()


def carregar_reg():
    if os.path.exists(REG):
        return json.load(open(REG, encoding="utf-8"))
    return {}


def plano(keys):
    reg = carregar_reg()
    por_arquivo = {}
    for k in keys:
        fn, pid = k.split(":")
        por_arquivo.setdefault(fn, []).append(int(pid))
    recs = []
    for fn, pids in por_arquivo.items():
        p = os.path.join(DATA, fn)
        env = UnityPy.load(p)
        objs = {o.path_id: o for o in env.objects if o.type.name == "Texture2D"}
        for pid in pids:
            key = "%s:%d" % (fn, pid)
            obj = objs[pid]
            tt = obj.read_typetree()
            w, h = tt["m_Width"], tt["m_Height"]
            sd = tt.get("m_StreamData") or {}
            src, s1 = block(os.path.join(PREV, stem(key) + "_before.png"))
            dst, s2 = block(os.path.join(PREV, stem(key) + "_after.png"))
            assert s1 == s2 == (w, h), (key, s1, s2, w, h)
            r = dict(key=key, name=tt["m_Name"], w=w, h=h, block_len=len(src),
                     md5_orig=md5b(src), md5_novo=md5b(dst),
                     stream=bool(sd.get("path")), path=sd.get("path", ""))
            if r["stream"]:
                r["arquivo"] = os.path.basename(sd.get("path"))
                r["abs_offset"] = int(sd.get("offset", 0))
                with open(os.path.join(DATA, r["arquivo"]), "rb") as f:
                    f.seek(r["abs_offset"])
                    r["confere"] = f.read(r["block_len"]) == src
            else:
                raw = obj.get_raw_data()
                i = raw.find(src)
                r["arquivo"] = fn
                r["abs_offset"] = obj.byte_start + i if i >= 0 else None
                r["confere"] = i >= 0 and raw.find(src, i + 1) < 0
                r["raw_off"] = i
            recs.append(r)
        del objs, env
        gc.collect()
    return recs


def aplicar(recs):
    reg = carregar_reg()
    for arq in sorted({r["arquivo"] for r in recs}):
        rs = [r for r in recs if r["arquivo"] == arq]
        p = os.path.join(DATA, arq)
        print("  %s (%d blocos)" % (arq, len(rs)))
        with open(p, "r+b") as f:
            for r in rs:
                novo, _ = block(os.path.join(PREV, stem(r["key"]) + "_after.png"))
                f.seek(r["abs_offset"])
                atual = f.read(r["block_len"])
                if atual == novo:
                    print("     %-28s ja identico" % r["key"]); continue
                if md5b(atual) != r["md5_orig"]:
                    print("     %-28s ABORTA (atual != original)" % r["key"]); continue
                f.seek(r["abs_offset"])
                f.write(novo)
                f.flush()
                f.seek(r["abs_offset"])
                ok = f.read(r["block_len"]) == novo
                print("     %-28s off=%-11d %s" % (r["key"], r["abs_offset"], "OK" if ok else "FALHOU"))
                reg[r["key"]] = dict(arquivo=arq, abs_offset=r["abs_offset"], block_len=r["block_len"],
                                     md5_orig=r["md5_orig"], md5_novo=r["md5_novo"], w=r["w"], h=r["h"],
                                     nome=r["name"])
    json.dump(reg, open(REG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("  registro: %d entradas" % len(reg))


def verificar(keys):
    reg = carregar_reg()
    por_arquivo = {}
    for k in keys:
        por_arquivo.setdefault(k.split(":")[0], []).append(k)
    ok = 0
    for fn, ks in por_arquivo.items():
        env = UnityPy.load(os.path.join(DATA, fn))
        objs = {o.path_id: o for o in env.objects if o.type.name == "Texture2D"}
        for k in ks:
            pid = int(k.split(":")[1])
            img = objs[pid].read().image.convert("RGBA")
            esp = Image.open(os.path.join(PREV, stem(k) + "_after.png")).convert("RGBA")
            dec = img.tobytes() == esp.tobytes()
            with open(os.path.join(DATA, reg[k]["arquivo"]), "rb") as f:
                f.seek(reg[k]["abs_offset"])
                blob = f.read(reg[k]["block_len"])
            cru = md5b(blob) == reg[k]["md5_novo"]
            print("     %-28s decoded=%s raw=%s" % (k, dec, cru))
            ok += 1 if (dec and cru) else 0
        del objs, env
        gc.collect()
    print("  verify: %d/%d" % (ok, len(keys)))


if __name__ == "__main__":
    modo = sys.argv[1]
    keys = sys.argv[2:]
    if modo == "--apply":
        recs = plano(keys)
        for r in recs:
            print("  plano:", json.dumps(r, ensure_ascii=False))
        if not all(r.get("confere") for r in recs):
            raise SystemExit("ABORTADO: algum bloco original nao foi localizado/nao e unico")
        aplicar(recs)
        verificar(keys)
    elif modo == "--verify":
        verificar(keys)
    else:
        for r in plano(keys):
            print("  plano:", json.dumps(r, ensure_ascii=False))
