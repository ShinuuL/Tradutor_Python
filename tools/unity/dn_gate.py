"""Gate do patch de displayName: le do DISCO os arquivos instalados e compara com o
backup pre-patch (_pre_dn_backup) - contagem de objetos por tipo, campos de chave
intactos, e zero CJK nos campos de nome.
"""
import os, re, gc, json, hashlib, collections, sys
import UnityPy

GAME = r"D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-"
DATA = os.path.join(GAME, "V_ikusei_Data")
PREBK = os.path.join(GAME, "_pre_dn_backup")
FILES = ["sharedassets0.assets", "sharedassets2.assets", "sharedassets5.assets", "level2", "level4"]
CJK = re.compile(r"[\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]")
base = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"
mp = json.load(open(os.path.join(base, "dn_en_final.json"), encoding="utf-8"))


def md5(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest().upper()


def is_name(k, path, fname):
    return k == "displayName" or (k == "m_text" and fname == "level4") or \
           (k == "message" and "stopComments" in path)


def walk(node, path, out, fname):
    if isinstance(node, dict):
        for k, v in node.items():
            p = f"{path}.{k}" if path else k
            if isinstance(v, str) and is_name(k, p, fname):
                out.append((p, v))
            walk(v, p, out, fname)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            walk(v, f"{path}[{i}]", out, fname)


def tipos(path):
    env = UnityPy.load(path)
    c = collections.Counter(o.type.name for o in env.objects)
    ids = {o.path_id for o in env.objects}
    del env
    gc.collect()
    return c, ids


falhas = 0
for fname in FILES:
    p = os.path.join(DATA, fname)
    bk = os.path.join(PREBK, fname)
    print("=" * 30, fname)
    print(f"   instalado: {os.path.getsize(p)} B  md5 {md5(p)}")
    if os.path.exists(bk):
        print(f"   pre-patch: {os.path.getsize(bk)} B  md5 {md5(bk)}")
        c1, ids1 = tipos(p)
        c2, ids2 = tipos(bk)
        dif = {k: (c2.get(k, 0), c1.get(k, 0)) for k in set(c1) | set(c2) if c1.get(k, 0) != c2.get(k, 0)}
        print(f"   objetos: instalado={sum(c1.values())} pre-patch={sum(c2.values())} | tipos divergentes: {dif or 'nenhum'}")
        print(f"   path_ids iguais: {ids1 == ids2} (instalado={len(ids1)} pre={len(ids2)})")
    else:
        print("   (sem backup pre-patch)")

    env = UnityPy.load(p)
    nomes, com_cjk, chaves = [], [], []
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour":
            continue
        try:
            tt = obj.read_typetree()
        except Exception:
            continue
        campos = []
        walk(tt, "", campos, fname)
        for path, v in campos:
            nomes.append((obj.path_id, path, v))
            if CJK.search(v):
                com_cjk.append((obj.path_id, path, v))
        for k in ("itemId", "actionId", "nodeId", "bindingNodeId", "scenarioId", "eventId", "storeId", "m_Name"):
            if k in tt and isinstance(tt[k], str) and CJK.search(tt[k]):
                chaves.append((obj.path_id, k, tt[k]))
    print(f"   campos de nome: {len(nomes)} | com CJK: {len(com_cjk)}")
    for x in com_cjk[:5]:
        print("      CJK:", x)
    print(f"   campos de chave com CJK (esperado: nodeId/bindingNodeId/m_Name/etc): {len(chaves)}")
    amostra = [x for x in nomes if x[0] in (1015, 1001, 990, 238, 242, 233, 230, 2720, 2765, 1570)][:24]
    for pid, path, v in amostra:
        print(f"      pid {pid:5d} {path:46s} = {v!r}")
    del env
    gc.collect()
    if com_cjk:
        falhas += 1

print("\n=== arquivos com CJK remanescente em campos de nome:", falhas, "===")
print("=== sobras .novo na pasta do jogo ===")
for f in os.listdir(DATA):
    if f.endswith(".novo"):
        print("   ", f)
