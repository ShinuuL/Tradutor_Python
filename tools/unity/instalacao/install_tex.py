import os, sys, json, shutil, hashlib, gc
import UnityPy
from PIL import Image

WT = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"
GAME = r"D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-"
DATA = os.path.join(GAME, "V_ikusei_Data")
BK = os.path.join(WT, "texbackup")
BLOBS = os.path.join(BK, "blobs")

def md5(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest().upper()

def block_from_png(png, w, h):
    im = Image.open(png).convert("RGBA")
    if im.size != (w, h):
        raise ValueError("dimensao %s != %sx%s" % (im.size, w, h))
    return im.transpose(Image.FLIP_TOP_BOTTOM).tobytes()

def locate():
    idx = json.load(open(os.path.join(WT, "texstage", "preview_index.json"), encoding="utf-8"))
    by_file = {}
    for e in idx:
        by_file.setdefault(e["file"], []).append(e)
    out = []
    for fn, entries in by_file.items():
        p = os.path.join(DATA, fn)
        print("  abrindo %s ..." % fn)
        env = UnityPy.load(p)
        objs = {o.path_id: o for o in env.objects if o.type.name == "Texture2D"}
        for e in entries:
            pid = e["pid"]
            stem = fn.replace(".assets", "")
            png = os.path.join(WT, "texstage", "preview", "%s__%s_after.png" % (stem, pid))
            obj = objs.get(pid)
            if obj is None:
                out.append({"key": e["key"], "erro": "objeto ausente"})
                continue
            tt = obj.read_typetree()
            fmt = tt.get("m_TextureFormat")
            w, h = tt.get("m_Width"), tt.get("m_Height")
            sd = tt.get("m_StreamData") or {}
            rec = {"key": e["key"], "file": fn, "pid": pid, "name": e["name"],
                   "w": w, "h": h, "fmt": fmt, "png": png,
                   "stream": bool(sd.get("path"))}
            if fmt != 4:
                rec["skip"] = "formato %s != RGBA32" % fmt
                out.append(rec); continue
            if rec["stream"]:
                rec["skip"] = "m_StreamData (nao esperado)"
                out.append(rec); continue
            raw = obj.get_raw_data()
            orig = block_from_png(png.replace("_after", "_before"), w, h) if os.path.isfile(png.replace("_after", "_before")) else None
            # localiza o bloco ORIGINAL (before) dentro do objeto; se nao houver before, usa o dump
            probe = orig
            if probe is None:
                dump = os.path.join(WT, "texdump", "%s__%s.png" % (e["name"], pid))
                probe = block_from_png(dump, w, h)
            i = raw.find(probe)
            if i < 0 and probe is not orig:
                i = raw.find(orig) if orig else -1
            if i < 0:
                rec["skip"] = "bloco original nao localizado no raw"
                out.append(rec); continue
            if raw.find(probe, i + 1) >= 0:
                rec["skip"] = "bloco original ambiguo (multiocorrencia)"
                out.append(rec); continue
            abs_off = obj.byte_start + i
            blen = w * h * 4
            if len(probe) != blen:
                rec["skip"] = "tamanho do bloco %d != %d" % (len(probe), blen)
                out.append(rec); continue
            if raw[i:i + blen] != probe:
                rec["skip"] = "bloco localizado nao confere"
                out.append(rec); continue
            rec.update({"abs_offset": abs_off, "block_len": blen, "raw_off": i})
            out.append(rec)
        del objs, env
        gc.collect()
    return out

def backup(recs, files):
    os.makedirs(BLOBS, exist_ok=True)
    meta_path = os.path.join(BK, "originals.json")
    orig = json.load(open(meta_path, encoding="utf-8")) if os.path.isfile(meta_path) else []
    have = {r["key"] for r in orig}
    for fn in files:
        src = os.path.join(DATA, fn)
        pre = os.path.join(BK, fn + ".pre")
        if not os.path.isfile(pre):
            print("  copiando %s -> %s" % (fn, os.path.basename(pre)))
            shutil.copy2(src, pre)
        else:
            print("  copia ja existe: %s" % os.path.basename(pre))
    for r in recs:
        if r.get("skip") or "abs_offset" not in r:
            continue
        if r["key"] in have:
            continue
        with open(os.path.join(DATA, r["file"]), "rb") as f:
            f.seek(r["abs_offset"])
            blob = f.read(r["block_len"])
        bp = os.path.join(BLOBS, r["key"].replace(":", "_") + ".bin")
        open(bp, "wb").write(blob)
        orig.append({"key": r["key"], "file": r["file"], "pid": r["pid"],
                     "offset": r["abs_offset"], "length": r["block_len"],
                     "blob": os.path.relpath(bp, WT), "md5": hashlib.md5(blob).hexdigest().upper()})
    json.dump(orig, open(meta_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("  originals.json: %d registros" % len(orig))

def apply(recs):
    por_arq = {}
    for r in recs:
        if r.get("skip") or "abs_offset" not in r:
            continue
        por_arq.setdefault(r["file"], []).append(r)
    ok = 0
    for fn, rs in por_arq.items():
        p = os.path.join(DATA, fn)
        print("  escrevendo %d blocos em %s" % (len(rs), fn))
        with open(p, "r+b") as f:
            for r in rs:
                novo = block_from_png(r["png"], r["w"], r["h"])
                if len(novo) != r["block_len"]:
                    print("     %-22s ABORTA: tamanho %d != %d" % (r["key"], len(novo), r["block_len"]))
                    continue
                f.seek(r["abs_offset"])
                atual = f.read(r["block_len"])
                if atual == novo:
                    print("     %-22s ja identico, nada a fazer" % r["key"])
                    ok += 1
                    continue
                f.seek(r["abs_offset"])
                f.write(novo)
                f.flush()
                # relê
                f.seek(r["abs_offset"])
                back = f.read(r["block_len"])
                st = "OK" if back == novo else "FALHOU"
                if st == "OK":
                    ok += 1
                print("     %-22s off=%-9d %s" % (r["key"], r["abs_offset"], st))
    print("  blocos escritos: %d" % ok)

def verify(recs):
    por_arq = {}
    for r in recs:
        if r.get("skip") or "abs_offset" not in r:
            continue
        por_arq.setdefault(r["file"], []).append(r)
    tot = ok = 0
    for fn, rs in por_arq.items():
        p = os.path.join(DATA, fn)
        print("  verificando %s (%d)" % (fn, len(rs)))
        env = UnityPy.load(p)
        objs = {o.path_id: o for o in env.objects if o.type.name == "Texture2D"}
        n_objs = len([o for o in env.objects])
        print("     objetos no arquivo: %d" % n_objs)
        for r in rs:
            tot += 1
            obj = objs.get(r["pid"])
            novo = block_from_png(r["png"], r["w"], r["h"])
            tt = obj.read_typetree()
            w, h = tt.get("m_Width"), tt.get("m_Height")
            img = obj.read().image.convert("RGBA")
            esperado = Image.open(r["png"]).convert("RGBA")
            igual = (img.size == esperado.size) and (img.tobytes() == esperado.tobytes())
            with open(p, "rb") as f:
                f.seek(r["abs_offset"])
                cru = f.read(r["block_len"])
            cru_ok = (cru == novo)
            st = "OK" if (igual and cru_ok) else "FALHOU (decoded=%s raw=%s)" % (igual, cru_ok)
            if igual and cru_ok:
                ok += 1
            print("     %-22s %s" % (r["key"], st))
        del objs, env
        gc.collect()
    print("  verify: %d/%d" % (ok, tot))

if __name__ == "__main__":
    modo = sys.argv[1] if len(sys.argv) > 1 else "--locate"
    if modo == "--locate":
        recs = locate()
        json.dump(recs, open(os.path.join(WT, "texoffsets.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        skip = [r for r in recs if r.get("skip")]
        prontos = [r for r in recs if not r.get("skip") and "abs_offset" in r]
        print()
        print("prontos: %d   pulados: %d" % (len(prontos), len(skip)))
        for r in skip:
            print("  SKIP %-22s %s" % (r["key"], r.get("skip") or r.get("erro")))
        print("  offsets salvos em texoffsets.json")
    else:
        recs = json.load(open(os.path.join(WT, "texoffsets.json"), encoding="utf-8"))
        prontos = [r for r in recs if not r.get("skip") and "abs_offset" in r]
        if modo == "--backup":
            print("=== backup ===")
            backup(prontos, sorted({r["file"] for r in prontos}))
        elif modo == "--apply":
            print("=== apply (%d blocos) ===" % len(prontos))
            apply(prontos)
        elif modo == "--verify":
            print("=== verify ===")
            verify(prontos)
