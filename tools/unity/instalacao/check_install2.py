import os, json, gc
import UnityPy

WT = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"
GAME = r"D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-"
DATA = os.path.join(GAME, "V_ikusei_Data")
BK = os.path.join(WT, "texbackup")

recs = []
for f in ("texoffsets.json", "dxt1_offsets.json"):
    for r in json.load(open(os.path.join(WT, f), encoding="utf-8")):
        if not r.get("skip") and "abs_offset" in r:
            recs.append({"key": r["key"], "file": r["file"], "offset": r["abs_offset"], "length": r["block_len"]})

print("=== 1. tamanho dos arquivos ===")
for fn in ("resources.assets", "sharedassets0.assets"):
    a = os.path.getsize(os.path.join(BK, fn + ".pre"))
    b = os.path.getsize(os.path.join(DATA, fn))
    print("  %-24s pre=%-12d atual=%-12d %s" % (fn, a, b, "IGUAL" if a == b else "DIFERENTE!"))

print()
print("=== 2. objetos (tipo + path_id) ===")
for fn in ("resources.assets", "sharedassets0.assets"):
    e1 = UnityPy.load(os.path.join(BK, fn + ".pre"))
    ids1 = [(o.type.name, o.path_id) for o in e1.objects]
    del e1; gc.collect()
    e2 = UnityPy.load(os.path.join(DATA, fn))
    ids2 = [(o.type.name, o.path_id) for o in e2.objects]
    del e2; gc.collect()
    print("  %-24s pre=%-5d atual=%-5d  %s" % (fn, len(ids1), len(ids2), "IDENTICOS" if ids1 == ids2 else "DIFERENTES!"))

print()
print("=== 3. bytes divergentes vs regioes previstas ===")
for fn in ("resources.assets", "sharedassets0.assets"):
    esperadas = sorted((r["offset"], r["offset"] + r["length"]) for r in recs if r["file"] == fn)
    merged = []
    for s, e in esperadas:
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    difs = []
    CH = 8 << 20
    with open(os.path.join(BK, fn + ".pre"), "rb") as fa, open(os.path.join(DATA, fn), "rb") as fb:
        pos = 0
        while True:
            a = fa.read(CH); b = fb.read(CH)
            if not a and not b:
                break
            if a != b:
                for i in range(min(len(a), len(b))):
                    if a[i] != b[i]:
                        difs.append(pos + i)
            pos += len(a)
    ranges = []
    for o in difs:
        if ranges and o == ranges[-1][1]:
            ranges[-1][1] = o + 1
        else:
            ranges.append([o, o + 1])
    fora = [(s, e) for s, e in ranges if not any(s >= ms and e <= me for ms, me in merged)]
    intocados = [m for m in merged if not any(s < m[1] and e > m[0] for s, e in ranges)]
    print("  %-24s regioes previstas=%d  intervalos divergentes=%d  bytes divergentes=%d" % (fn, len(merged), len(ranges), sum(e - s for s, e in ranges)))
    print("     bytes fora das regioes previstas: %d%s" % (len(fora), "" if not fora else " -> " + str(fora[:5])))
    print("     regioes previstas sem alteracao: %d" % len(intocados))
