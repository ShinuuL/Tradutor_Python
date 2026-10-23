"""Traduz os campos de nome exibido (displayName / m_text / stopComments.message)
que ficaram em chines por terem sido classificados como 'id' na fase 1.

Uso:
  py -3.14 patch_dn.py --check     (so mostra o que mudaria)
  py -3.14 patch_dn.py --apply     (grava, valida em memoria, instala; backup pre-patch em _pre_dn_backup)

Licao aprendida: varias trocas no MESMO objeto exigem uma unica leitura/mutacao/gravacao
do typetree (senao a ultima gravacao desfaz as anteriores).
"""
import os, sys, json, gc, shutil, hashlib, re, collections, time
import UnityPy

GAME = r"D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-"
DATA = os.path.join(GAME, "V_ikusei_Data")
PREBK = os.path.join(GAME, "_pre_dn_backup")
BASE = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"

FILES = ["sharedassets0.assets", "sharedassets2.assets", "sharedassets5.assets", "level2", "level4"]
CJK = re.compile(r"[\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]")


def md5(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest().upper()


def is_name_field(k, path, fname):
    if k == "displayName":
        return True
    if k == "m_text" and fname == "level4":
        return True
    if k == "message" and "stopComments" in path:
        return True
    return False


def walk(node, path, out, fname):
    if isinstance(node, dict):
        for k, v in node.items():
            p = f"{path}.{k}" if path else k
            if isinstance(v, str) and is_name_field(k, p, fname):
                out.append((p, v))
            walk(v, p, out, fname)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            walk(v, f"{path}[{i}]", out, fname)


def set_path(tt, path, new):
    cur = tt
    for part in re.findall(r"[^.\[\]]+|\[\d+\]", path)[:-1]:
        cur = cur[int(part[1:-1])] if part.startswith("[") else cur[part]
    last = re.findall(r"[^.\[\]]+|\[\d+\]", path)[-1]
    if last.startswith("["):
        cur[int(last[1:-1])] = new
    else:
        cur[last] = new


def coletar(env, fname, mp):
    """-> (por_objeto, todos_os_campos_de_nome)"""
    por_obj = []
    todos = []
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour":
            continue
        try:
            tt = obj.read_typetree()
        except Exception:
            continue
        campos = []
        walk(tt, "", campos, fname)
        todos.extend((obj.path_id, p, v) for p, v in campos)
        mud = [(p, mp[v]) for p, v in campos if v in mp]
        if mud:
            por_obj.append((obj, mud))
    return por_obj, todos


def main(modo):
    mp = json.load(open(os.path.join(BASE, "dn_en_final.json"), encoding="utf-8"))
    print("mapa:", len(mp), "entradas")
    resumo = {}
    for fname in FILES:
        p = os.path.join(DATA, fname)
        env = UnityPy.load(p)
        por_obj, todos = coletar(env, fname, mp)
        n_trocas = sum(len(m) for _, m in por_obj)
        cjk_antes = sum(1 for _, _, v in todos if CJK.search(v))
        print(f"\n=== {fname}")
        print(f"    campos de nome: {len(todos)} | com CJK: {cjk_antes} | trocas previstas: {n_trocas} "
              f"| objetos afetados: {len(por_obj)}")
        if modo != "--apply":
            del env
            gc.collect()
            continue
        for obj, mud in por_obj:
            tt = obj.read_typetree()
            for path, new in mud:
                set_path(tt, path, new)
            obj.save_typetree(tt)
        data = env.file.save()
        del env
        gc.collect()

        # valida em memoria
        env2 = UnityPy.load(data)
        _, todos2 = coletar(env2, fname, mp)
        restou = [(pid, path, v) for pid, path, v in todos2 if CJK.search(v)]
        n_eng = sum(1 for _, _, v in todos2 if not CJK.search(v))
        del env2
        gc.collect()
        print(f"    verify(memoria): campos de nome={len(todos2)} | ainda com CJK={len(restou)} | sem CJK={n_eng}")
        for r in restou[:8]:
            print("      RESTA:", r)
        resumo[fname] = (len(todos2), len(restou))
        if restou:
            print("    !! NAO instalado")
            continue
        os.makedirs(PREBK, exist_ok=True)
        bk = os.path.join(PREBK, fname)
        if not os.path.exists(bk):
            shutil.copyfile(p, bk)
        with open(p, "wb") as fh:
            fh.write(data)
        time.sleep(0.05)
        print(f"    INSTALADO. md5 {md5(p)} tamanho {os.path.getsize(p)}")

    print("\n=== resumo ===")
    for k, v in resumo.items():
        print(f"   {k:24s} campos={v[0]:4d} CJK_restante={v[1]}")
    print("backup pre-patch:", PREBK)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "--check")
