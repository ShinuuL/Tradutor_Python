import os, sys, json, struct, gc, hashlib
import numpy as np
from PIL import Image
import UnityPy
import texture2ddecoder

WT = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"
GAME = r"D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-"
DATA = os.path.join(GAME, "V_ikusei_Data")
BK = os.path.join(WT, "texbackup")
BLOBS = os.path.join(BK, "blobs")

ALVOS = [("resources.assets", 213), ("resources.assets", 195), ("resources.assets", 93),
         ("resources.assets", 233), ("resources.assets", 313), ("resources.assets", 166),
         ("resources.assets", 300), ("resources.assets", 304), ("sharedassets0.assets", 14), ("sharedassets0.assets", 22),
         ("sharedassets0.assets", 23), ("sharedassets0.assets", 25), ("sharedassets0.assets", 38)]


def dec_bc1(data, w, h):
    """decodifica DXT1 e devolve RGBA em ordem de IMAGEM (top-down)"""
    a = np.frombuffer(texture2ddecoder.decode_bc1(bytes(data), w, h), dtype=np.uint8).reshape(h, w, 4).copy()
    a[:, :, [0, 2]] = a[:, :, [2, 0]]      # biblioteca devolve BGRA
    return a[::-1]                          # arquivo e bottom-up, imagem e top-down


def to565(r, g, b):
    return ((int(r) >> 3) << 11) | ((int(g) >> 2) << 5) | (int(b) >> 3)


def from565(c):
    r = (c >> 11) & 0x1F
    g = (c >> 5) & 0x3F
    b = c & 0x1F
    return np.array([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)], dtype=np.float32)


def encode_block(px):
    """px: (16,3) uint8 -> 8 bytes BC1 (modo 4 cores)"""
    mins = px.min(axis=0)
    maxs = px.max(axis=0)
    c0 = to565(*maxs)
    c1 = to565(*mins)
    if c0 < c1:
        c0, c1 = c1, c0
    if c0 == c1:
        return struct.pack("<HHI", c0, c1, 0)
    p0 = from565(c0)
    p1 = from565(c1)
    pal = np.stack([p0, p1, (2 * p0 + p1) / 3.0, (p0 + 2 * p1) / 3.0])
    d = ((px[:, None, :].astype(np.float32) - pal[None, :, :]) ** 2).sum(axis=2)
    idx = d.argmin(axis=1).astype(np.uint32)
    bits = 0
    for i in range(16):
        bits |= int(idx[i]) << (2 * i)
    return struct.pack("<HHI", c0, c1, bits)


def selftest():
    rng = np.random.default_rng(7)
    px = rng.integers(0, 256, size=(16, 3), dtype=np.uint8)
    enc = encode_block(px)
    dec = dec_bc1(enc, 4, 4)[:, :, :3].reshape(-1, 3)
    print("  selftest bloco aleatorio: maxdiff=%d (esperado <= ~30)" % np.abs(dec.astype(np.int16) - px.astype(np.int16)).max())
    flat = np.full((16, 3), 137, dtype=np.uint8)
    dec2 = dec_bc1(encode_block(flat), 4, 4)[:, :, :3].reshape(-1, 3)
    print("  selftest bloco chapado:   maxdiff=%d (esperado 0)" % np.abs(dec2.astype(np.int16) - flat.astype(np.int16)).max())


def processar(modo):
    orig = json.load(open(os.path.join(BK, "originals.json"), encoding="utf-8"))
    have = {r["key"] for r in orig}
    res = []
    for fn, pid in ALVOS:
        p = os.path.join(DATA, fn)
        env = UnityPy.load(p)
        obj = None
        for o in env.objects:
            if o.type.name == "Texture2D" and o.path_id == pid:
                obj = o
                break
        key = "%s:%d" % (fn, pid)
        stem = fn.replace(".assets", "")
        if obj is None:
            print("  %-28s OBJETO AUSENTE" % key)
            continue
        tt = obj.read_typetree()
        w, h = tt["m_Width"], tt["m_Height"]
        data = bytes(tt["image data"])
        raw = obj.get_raw_data()
        off = raw.find(data)
        if off < 0 or raw.find(data, off + 1) >= 0:
            print("  %-28s NAO LOCALIZADO (off=%d)" % (key, off))
            continue
        atual = np.asarray(obj.read().image.convert("RGBA"))
        dec = dec_bc1(data, w, h)
        dif = np.abs(dec[:, :, :3].astype(np.int16) - atual[:, :, :3].astype(np.int16)).max()
        if dif != 0:
            print("  %-28s decode nao confere (maxdiff=%d) — abortado" % (key, dif))
            continue
        png = os.path.join(WT, "texstage", "preview", "%s__%s_after.png" % (stem, pid))
        novo = np.asarray(Image.open(png).convert("RGB"))
        if novo.shape[:2] != (h, w):
            print("  %-28s DIM %s != %dx%d" % (key, novo.shape[:2], w, h))
            continue
        # ordem de arquivo = bottom-up
        novo_f = novo[::-1]
        orig_f = dec[::-1, :, :3]
        by, bx = h // 4, w // 4
        merged = bytearray(data)
        alterados = 0
        for j in range(by):
            for i in range(bx):
                sl = (slice(j * 4, (j + 1) * 4), slice(i * 4, (i + 1) * 4))
                nb = novo_f[sl].reshape(-1, 3)
                ob = orig_f[sl].reshape(-1, 3)
                if np.array_equal(nb, ob):
                    continue
                k = (j * bx + i) * 8
                merged[k:k + 8] = encode_block(nb)
                alterados += 1
        total = by * bx
        md5_orig = hashlib.md5(data).hexdigest().upper()
        rec = {"key": key, "file": fn, "pid": pid, "name": tt.get("m_Name"), "w": w, "h": h,
               "raw_off": off, "abs_offset": obj.byte_start + off, "block_len": len(data),
               "blocos_total": total, "blocos_alterados": alterados,
               "frac_alterada": round(alterados / float(total), 4), "md5_original": md5_orig}
        print("  %-28s %4dx%-4d off=%-9d blocos alterados %d/%d (%.1f%%)" % (
            key, w, h, rec["abs_offset"], alterados, total, 100.0 * alterados / total))
        if modo == "--apply" and alterados:
            with open(p, "rb") as f:
                f.seek(rec["abs_offset"])
                blob = f.read(len(data))
            if hashlib.md5(blob).hexdigest().upper() != md5_orig:
                print("     ABORTA: conteudo no disco difere do esperado")
                del env, obj
                gc.collect()
                continue
            bp = os.path.join(BLOBS, key.replace(":", "_") + ".bin")
            if key not in have:
                open(bp, "wb").write(blob)
                orig.append({"key": key, "file": fn, "pid": pid, "offset": rec["abs_offset"],
                             "length": len(data), "blob": os.path.relpath(bp, WT), "md5": md5_orig})
            with open(p, "r+b") as f:
                f.seek(rec["abs_offset"])
                f.write(bytes(merged))
        res.append(rec)
        del env, obj
        gc.collect()
    if modo == "--apply":
        json.dump(orig, open(os.path.join(BK, "originals.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(res, open(os.path.join(WT, "dxt1_offsets.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("  registros: %d" % len(res))


def verificar():
    res = json.load(open(os.path.join(WT, "dxt1_offsets.json"), encoding="utf-8"))
    tot = ok = 0
    for r in res:
        p = os.path.join(DATA, r["file"])
        env = UnityPy.load(p)
        obj = [o for o in env.objects if o.type.name == "Texture2D" and o.path_id == r["pid"]][0]
        tt = obj.read_typetree()
        data = bytes(tt["image data"])
        dec = dec_bc1(data, r["w"], r["h"])
        stem = r["file"].replace(".assets", "")
        png = os.path.join(WT, "texstage", "preview", "%s__%s_after.png" % (stem, r["pid"]))
        alvo = np.asarray(Image.open(png).convert("RGB")).astype(np.int16)
        err = np.abs(dec[:, :, :3].astype(np.int16) - alvo)
        # blocos preservados byte a byte
        blob = open(os.path.join(BLOBS, r["key"].replace(":", "_") + ".bin"), "rb").read()
        by, bx = r["h"] // 4, r["w"] // 4
        preserv = soma = 0
        for j in range(by):
            for i in range(bx):
                k = (j * bx + i) * 8
                ob = blob[k:k + 8]
                nb = data[k:k + 8]
                if ob == nb:
                    preserv += 1
                soma += 1
        # quantos blocos eram inalterados no plano (deveriam ser preservados)
        tot += 1
        bom = err.max() <= 60 and err.mean() < 6
        if bom:
            ok += 1
        print("  %-28s maxerr=%-3d meanerr=%.2f  blocos iguais ao original: %d/%d  %s" % (
            r["key"], err.max(), err.mean(), preserv, soma, "OK" if bom else "SUSPEITO"))
        del env, obj
        gc.collect()
    print("  verify: %d/%d" % (ok, tot))


if __name__ == "__main__":
    modo = sys.argv[1] if len(sys.argv) > 1 else "--dry"
    if modo == "--selftest":
        selftest()
    elif modo == "--verify":
        verificar()
    else:
        processar(modo)
