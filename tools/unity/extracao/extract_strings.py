import os, re, collections, json, sys
import UnityPy

GAME = r"D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-"
DATA = os.path.join(GAME, "V_ikusei_Data")

CJK = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
KANA = re.compile(r"[\u3040-\u30ff]")

def walk(o, out, path=""):
    if isinstance(o, str):
        if CJK.search(o) or KANA.search(o):
            out.append((path, o))
    elif isinstance(o, (list, tuple)):
        for i, v in enumerate(o):
            walk(v, out, f"{path}[{i}]")
    elif isinstance(o, dict):
        for k, v in o.items():
            walk(v, out, f"{path}.{k}")
    elif hasattr(o, "__dict__"):
        for k, v in vars(o).items():
            if k.startswith("_"):
                continue
            walk(v, out, f"{path}.{k}")

files = [f for f in os.listdir(DATA) if os.path.isfile(os.path.join(DATA, f))
         and (f.endswith(".assets") or f.startswith("level"))]
files = sorted(files, key=lambda f: os.path.getsize(os.path.join(DATA, f)))

summary = []
errors = collections.Counter()
for f in files:
    path = os.path.join(DATA, f)
    try:
        env = UnityPy.load(path)
    except Exception as e:
        errors[f"load:{f}"] += 1
        continue
    hits = []
    typecount = collections.Counter()
    for obj in env.objects:
        try:
            d = obj.read_typetree()
        except Exception as e:
            errors[f"{obj.type.name}"] += 1
            continue
        out = []
        walk(d, out, obj.type.name)
        if out:
            typecount[obj.type.name] += len(out)
            hits.extend((obj.type.name, obj.path_id, p, s) for p, s in out)
    summary.append((f, len(hits), dict(typecount)))
    print(f"{f:32s} hits={len(hits):6d} {dict(typecount)}", flush=True)

print("\n== ERRORS ==", dict(errors))

# save all hits
with open(r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans\strings_all.jsonl", "w", encoding="utf-8") as fh:
    for f in files:
        pass
print("done")
