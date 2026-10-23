#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
apply_patch.py — aplica as traducoes (unit -> en) nos assets Unity do jogo.

Uso:
    python apply_patch.py --src <pasta com os .assets de origem> --out <pasta destino> \
                          --backup <pasta de backup> [--gamesrc <pasta real do jogo>] \
                          [--pass2 pass2_master.jsonl] [--pass3 pass3_master.jsonl]

Contrato:
  * --src e somente leitura (nunca e gravado).
  * --out recebe os arquivos prontos, com os mesmos nomes.
  * --backup recebe os originais intactos, caminho relativo preservado.
  * --gamesrc (opcional) e SOMENTE LEITURA: fallback para arquivos que faltarem
    em --src. As tres destinos sao bloqueados se cairem dentro do jogo.
  * --pass2 (opcional, default nenhum) injeta ocorrencias extras (coluna
    `speaker` dos CSVs e campos de exibicao de asset) com `en` embutido. Sem
    --pass2 e sem --pass3 o apply e byte-identico ao comportamento original.
  * --pass3 (opcional, default nenhum) injeta a ultima rodada (lacunas +
    bloqueado-dll visivel + colisao de nome folha resolvida). Mesmo contrato do
    --pass2: substitui a ocorrencia da rodada 1 do mesmo alvo e nao altera o
    resultado quando ausente.

Caminho `field` e parseado de forma generica:
    "MonoBehaviour.m_text"                      -> dict['m_text']
    "MonoBehaviour.situationVisualSets[0].entries[2].comment"
    "MonoBehaviour._rig.SubRigs[0].Name"
    "AnimatorController.m_TOS[0][1]"            -> aceita lista E tupla
Antes de trocar, o valor atual tem de ser EXATAMENTE igual ao `text` do master;
se divergir, registra em apply_failures.json e NAO troca.

CSVs (source "csv:...") nao passam por campo de typetree: o m_Script do
TextAsset e lido, parseado com csv.reader, as celulas trocadas e o CSV inteiro
re-encodado com csv.writer (QUOTE_MINIMAL, terminador do original, BOM do
original, mesmo numero de linhas/colunas).
"""

import argparse
import csv
import glob
import hashlib
import io
import json
import os
import re
import shutil
import sys
from collections import defaultdict

try:
    import UnityPy
except ImportError:
    sys.exit("UnityPy nao encontrado neste interpretador.")

HERE = os.path.dirname(os.path.abspath(__file__))

# Raizes protegidas (somente leitura). Nada e escrito aqui em hipotese alguma.
GAMES_ROOT = "D:\\Segredo"
GAME_DIR = (GAMES_ROOT
            + "\\[Ryuugames] RY-RJ01725309 (1)"
            + "\\ぱんきじしぇいく ゲーム総集編"
            + "\\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-"
            + "\\V_ikusei_Data")
PROTECTED_ROOTS = [GAMES_ROOT, GAME_DIR]

TOKEN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)((?:\[\d+\])*)$")
IDX_RE = re.compile(r"\[(\d+)\]")


# --------------------------------------------------------------- campo generico
def parse_field(field):
    """'Tipo.a.b[2].c[0][1]' -> ('Tipo', [('a', []), ('b', [2]), ('c', [0, 1])])"""
    if "." not in field:
        raise ValueError("caminho sem '.' em %r" % field)
    type_name, rest = field.split(".", 1)
    tokens = []
    for part in rest.split("."):
        m = TOKEN_RE.match(part)
        if not m:
            raise ValueError("trecho de caminho invalido: %r" % part)
        tokens.append((m.group(1), [int(x) for x in IDX_RE.findall(m.group(2))]))
    return type_name, tokens


def _walk(container, idxs):
    cur = container
    for i in idxs:
        if not isinstance(cur, (list, tuple)):
            raise TypeError("esperava lista/tupla, veio %s" % type(cur).__name__)
        if i < 0 or i >= len(cur):
            raise IndexError("indice %d fora do range (%d)" % (i, len(cur)))
        cur = cur[i]
    return cur


def get_path(typetree, tokens):
    cur = typetree
    for name, idxs in tokens:
        if not isinstance(cur, dict) or name not in cur:
            raise KeyError("campo %r nao existe no typetree" % name)
        cur = _walk(cur[name], idxs)
    return cur


def _set_index(container, idxs, value):
    """Reatribui preservando o tipo do container (tupla fica tupla)."""
    if not idxs:
        return value
    i = idxs[0]
    if not isinstance(container, (list, tuple)):
        raise TypeError("esperava lista/tupla, veio %s" % type(container).__name__)
    if i < 0 or i >= len(container):
        raise IndexError("indice %d fora do range (%d)" % (i, len(container)))
    novo = _set_index(container[i], idxs[1:], value)
    if isinstance(container, tuple):
        tmp = list(container)
        tmp[i] = novo
        return tuple(tmp)
    container[i] = novo
    return container


def set_path(typetree, tokens, value):
    cur = typetree
    for name, idxs in tokens[:-1]:
        if not isinstance(cur, dict) or name not in cur:
            raise KeyError("campo %r nao existe no typetree" % name)
        cur = _walk(cur[name], idxs)
    name, idxs = tokens[-1]
    if not isinstance(cur, dict) or name not in cur:
        raise KeyError("campo %r nao existe no typetree" % name)
    cur[name] = _set_index(cur[name], idxs, value)
    return typetree


# -------------------------------------------------------------------- csv
def _terminator(body):
    lf = body.count("\n")
    crlf = body.count("\r\n")
    return "\r\n" if (lf > 0 and crlf == lf) else "\n"


def reencode_csv(rows, terminator, trailing_newline):
    out = io.StringIO(newline="")
    csv.writer(out, delimiter=",", quotechar='"', quoting=csv.QUOTE_MINIMAL,
               lineterminator=terminator).writerows(rows)
    s = out.getvalue()
    if not trailing_newline and s.endswith(terminator):
        s = s[:-len(terminator)]
    return s


def split_script(script):
    """(tem_bom, corpo) preservando o BOM UTF-8 do TextAsset."""
    if script.startswith("\ufeff"):
        return True, script[1:]
    return False, script


def build_script(bom, body):
    return ("\ufeff" if bom else "") + body


# ------------------------------------------------------------------ util
def short(value, n=160):
    """repr enxuto para nao despejar um CSV de 131 kB dentro do JSON de falhas."""
    r = repr(value)
    if len(r) <= n:
        return r
    return r[:n] + "...<%d chars>" % len(value)


def md5_file(path):
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_inside(child, parent):
    try:
        a = os.path.realpath(child).replace("\\", "/").lower().rstrip("/")
        b = os.path.realpath(parent).replace("\\", "/").lower().rstrip("/")
    except (OSError, ValueError):
        return False
    return a == b or a.startswith(b + "/")


def occ_key(r):
    """Chave logica de uma ocorrencia (para o Pass 2 substituir a rodada 1)."""
    if r["source"].startswith("csv:"):
        return ("csv", r["file"], r["path_id"], r["csv"], r["row"], r["col"])
    return ("asset", r["file"], r["path_id"], r["type"], r["field"], r["text"])


def read_jsonl(path):
    """Le um .jsonl (uma linha JSON por ocorrencia)."""
    out = []
    with io.open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def load_translations(units_final, translations_dir):
    ids = set()
    with io.open(units_final, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                ids.add(json.loads(line)["unit"])

    trans, files_used, conflitos = {}, [], []
    for path in sorted(glob.glob(os.path.join(translations_dir, "batch_*.out.json"))):
        try:
            with io.open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (ValueError, OSError) as exc:
            # lote ainda sendo escrito por outro agente: pula e avisa
            print("  aviso: lote ignorado (%s): %s" % (os.path.basename(path), exc))
            continue
        items = data.get("items") if isinstance(data, dict) else data
        files_used.append(os.path.basename(path))
        for it in items:
            u, en = it.get("unit"), it.get("en")
            if not u or not isinstance(en, str) or not en.strip():
                continue
            if u in trans and trans[u] != en:
                conflitos.append(u)
            trans[u] = en
    extra = sorted(set(trans) - ids)
    return ids, trans, extra, files_used, conflitos


# ------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Aplica traducoes nos assets Unity (nunca escreve no jogo).")
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--backup", required=True)
    ap.add_argument("--gamesrc", default=None)
    ap.add_argument("--units", default=os.path.join(HERE, "units_final.jsonl"))
    ap.add_argument("--master", default=os.path.join(HERE, "strings_master.jsonl"))
    ap.add_argument("--translations", default=os.path.join(HERE, "translations"))
    ap.add_argument("--failures", default=os.path.join(HERE, "apply_failures.json"))
    ap.add_argument("--manifest", default=os.path.join(HERE, "patch_manifest.json"))
    ap.add_argument("--pass2", default=None,
                    help="jsonl opcional do Pass 2 (mesmo schema do master + 'en'). "
                         "Sem ele, o comportamento e identico ao apply_patch original.")
    ap.add_argument("--pass3", default=None,
                    help="jsonl opcional do Pass 3 (mesmo schema do master + 'en'). "
                         "Sem ele (e sem --pass2), o comportamento e identico ao "
                         "apply_patch original.")
    args = ap.parse_args(argv)

    src = os.path.abspath(args.src)
    out = os.path.abspath(args.out)
    bkp = os.path.abspath(args.backup)
    gamesrc = os.path.abspath(args.gamesrc) if args.gamesrc else None

    if not os.path.isdir(src):
        sys.exit("--src nao existe: %s" % src)

    # trava de seguranca: nada pode cair dentro do jogo real
    for dest in (out, bkp, args.failures, args.manifest):
        for raiz in PROTECTED_ROOTS + ([gamesrc] if gamesrc else []):
            if is_inside(dest, raiz):
                sys.exit("BLOQUEADO: %s esta dentro de %s (somente leitura)." % (dest, raiz))
    if gamesrc and is_inside(out, gamesrc):
        sys.exit("BLOQUEADO: --out dentro de --gamesrc.")
    if gamesrc and is_inside(bkp, gamesrc):
        sys.exit("BLOQUEADO: --backup dentro de --gamesrc.")

    # -------------------------------------------------- 1. traducoes
    ids, trans, extra, batch_files, conflitos = load_translations(args.units, args.translations)

    # Passes 2 e 3 (opcionais): o jsonl traz o schema do master + 'en'. Os units
    # nao existem em units_final.jsonl, entao entram em `ids`/`trans` aqui —
    # sem isso o guard "unit traduzido fora de units_final" dispararia.
    pass_rows = {}   # rotulo -> lista de linhas (ordem de insercao preservada)
    for label, path in (("pass2", args.pass2), ("pass3", args.pass3)):
        if not path:
            continue
        if not os.path.isfile(path):
            sys.exit("--%s nao existe: %s" % (label, path))
        rows_p = read_jsonl(path)
        for r in rows_p:
            u, en = r.get("unit"), r.get("en")
            if not u:
                sys.exit("%s: ocorrencia sem 'unit': %s" % (label, r.get("occ")))
            if not isinstance(en, str) or not en.strip():
                sys.exit("%s: unit %s sem 'en' valido" % (label, u))
            ids.add(u)
            if u in trans and trans[u] != en:
                conflitos.append(u)
            trans[u] = en
        print("%s (%s)       : %d ocorrencia(s), %d unit(s)"
              % (label, os.path.basename(path), len(rows_p),
                 len({r["unit"] for r in rows_p})))
        pass_rows[label] = rows_p
    if pass_rows:
        extra = sorted(set(trans) - ids)

    if extra:
        print("ERRO: %d unit(s) traduzido(s) fora de units_final.jsonl: %s"
              % (len(extra), ", ".join(extra[:20])))
        return 2
    if conflitos:
        print("ERRO: lotes com en divergente para o mesmo unit: %s"
              % ", ".join(sorted(set(conflitos))[:20]))
        return 2

    print("units em units_final.jsonl : %d" % len(ids))
    print("lotes encontrados          : %s" % (", ".join(batch_files) or "(nenhum)"))
    print("units com traducao         : %d" % len(trans))
    print("units sem traducao         : %d" % (len(ids) - len(trans)))

    # -------------------------------------------------- 2. master por arquivo
    master = []
    with io.open(args.master, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                master.append(json.loads(line))

    if pass_rows:
        # `occ` de cada passo comeca depois do ultimo da rodada 1: colisao = bug.
        vistos = {r["occ"] for r in master}
        for label, rows_p in pass_rows.items():
            dup = [r["occ"] for r in rows_p if r["occ"] in vistos]
            if dup:
                sys.exit("%s: occ duplicado em relacao ao master: %s"
                         % (label, ", ".join(dup[:10])))
            vistos.update(r["occ"] for r in rows_p)
        # cada passo SUBSTITUI a ocorrencia da rodada 1 (ou de um passo anterior)
        # do mesmo alvo (ex.: campos de asset que a rodada 1 classificou como
        # `id`/`fora-de-escopo` e deixou sem unit)
        for label, rows_p in pass_rows.items():
            keys = {occ_key(r) for r in rows_p}
            drop = [r for r in master if occ_key(r) in keys]
            if drop:
                master = [r for r in master if occ_key(r) not in keys]
                print("%s substitui       : %d ocorrencia(s) da rodada 1"
                      % (label, len(drop)))
            master.extend(rows_p)

    by_file = defaultdict(list)
    for r in master:
        by_file[r["file"]].append(r)

    need_file = {r["file"] for r in master if r["unit"] and r["unit"] in trans}
    failures, manifest_files, csvs = [], [], []
    aplicadas_by_file, falhas_by_file = defaultdict(int), defaultdict(int)

    def fail(occ, field, motivo, fname=None):
        row = {"occ": occ, "field": field, "motivo": motivo}
        if fname:
            row["file"] = fname
        failures.append(row)

    # -------------------------------------------------- 3. copia do backup
    os.makedirs(out, exist_ok=True)
    os.makedirs(bkp, exist_ok=True)

    src_files = []
    for root, _dirs, names in os.walk(src):
        for nm in names:
            full = os.path.join(root, nm)
            src_files.append((full, os.path.relpath(full, src).replace(os.sep, "/")))
    src_files.sort(key=lambda x: x[1])
    if not src_files:
        sys.exit("--src nao contem arquivos.")

    for full, rel in src_files:
        dst = os.path.join(bkp, *rel.split("/"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(full, dst)

    # -------------------------------------------------- 4. por arquivo
    for full, rel in src_files:
        occs = by_file.get(rel, [])
        if rel not in need_file:
            dst = os.path.join(out, *rel.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(full, dst)
            m1, m2 = md5_file(full), md5_file(dst)
            manifest_files.append({"nome": rel, "bytes_antes": os.path.getsize(full),
                                   "md5_antes": m1, "bytes_depois": os.path.getsize(dst),
                                   "md5_depois": m2, "modificado": m1 != m2})
            continue

        src_file = full
        if not os.path.isfile(src_file) and gamesrc and os.path.isfile(
                os.path.join(gamesrc, *rel.split("/"))):
            src_file = os.path.join(gamesrc, *rel.split("/"))
        if not os.path.isfile(src_file):
            for r in occs:
                if r["unit"] and r["unit"] in trans:
                    falhas_by_file[rel] += 1
                    fail(r["occ"], r["field"], "arquivo ausente em --src", rel)
            continue

        md_before = md5_file(src_file)
        size_before = os.path.getsize(src_file)
        env = UnityPy.load(src_file)
        objects = {(o.path_id, o.type.name): o for o in env.objects}
        cache = {}                       # (path_id, type) -> (obj, tt)
        dirty = set()
        res = {"aplicadas": 0, "falhas": 0}

        def get_tt(path_id, typ, occ, field):
            key = (path_id, typ)
            if key in cache:
                return cache[key][1]
            obj = objects.get(key)
            if obj is None:
                cache[key] = (None, None)
                falhas_by_file[rel] += 1
                fail(occ, field, "path_id=%s type=%s nao encontrado" % (path_id, typ), rel)
                return None
            try:
                tt = obj.read_typetree()
            except Exception as exc:
                cache[key] = (obj, None)
                falhas_by_file[rel] += 1
                fail(occ, field, "read_typetree falhou: %s" % exc, rel)
                return None
            cache[key] = (obj, tt)
            return tt

        csv_jobs = defaultdict(list)
        for r in occs:
            if r["source"].startswith("csv:"):
                # inclui tambem as ocorrencias SEM traducao: nas celulas de escolha
                # (uma ocorrencia por opcao) e preciso ver a celula inteira para
                # achar o indice de cada opcao.
                csv_jobs[(r["path_id"], r["csv"])].append(r)
                continue
            if not r["unit"] or r["unit"] not in trans:
                continue

            try:
                tname, tokens = parse_field(r["field"])
            except Exception as exc:
                res["falhas"] += 1
                falhas_by_file[rel] += 1
                fail(r["occ"], r["field"], "caminho invalido: %s" % exc, rel)
                continue
            if tname != r["type"]:
                res["falhas"] += 1
                falhas_by_file[rel] += 1
                fail(r["occ"], r["field"],
                     "tipo do campo (%s) != tipo do master (%s)" % (tname, r["type"]), rel)
                continue
            tt = get_tt(r["path_id"], r["type"], r["occ"], r["field"])
            if tt is None:
                res["falhas"] += 1
                continue
            try:
                atual = get_path(tt, tokens)
            except Exception as exc:
                res["falhas"] += 1
                falhas_by_file[rel] += 1
                fail(r["occ"], r["field"], "nao resolveu: %s" % exc, rel)
                continue
            if not isinstance(atual, str):
                res["falhas"] += 1
                falhas_by_file[rel] += 1
                fail(r["occ"], r["field"], "valor nao e string (%s)" % type(atual).__name__, rel)
                continue
            if atual != r["text"]:
                res["falhas"] += 1
                falhas_by_file[rel] += 1
                fail(r["occ"], r["field"],
                     "GUARD divergente: typetree=%s master=%s"
                     % (short(atual), short(r["text"])), rel)
                continue
            try:
                set_path(tt, tokens, trans[r["unit"]])
            except Exception as exc:
                res["falhas"] += 1
                falhas_by_file[rel] += 1
                fail(r["occ"], r["field"], "falhou ao gravar: %s" % exc, rel)
                continue
            dirty.add((r["path_id"], r["type"]))
            res["aplicadas"] += 1
            aplicadas_by_file[rel] += 1

        # ------------------------------------------------------- CSVs
        for (path_id, csvname), jobs in sorted(csv_jobs.items()):
            feitos = set()

            def csv_fail(j, motivo):
                res["falhas"] += 1
                falhas_by_file[rel] += 1
                fail(j["occ"], j["field"], motivo, rel)

            script_owner = get_tt(path_id, "TextAsset", jobs[0]["occ"], jobs[0]["field"])
            if script_owner is None:
                # get_tt ja registrou a falha para jobs[0]
                for j in jobs[1:]:
                    csv_fail(j, "TextAsset path_id=%s nao encontrado" % path_id)
                continue
            script = script_owner.get("m_Script")
            if not isinstance(script, str):
                for j in jobs:
                    csv_fail(j, "m_Script nao e string")
                continue

            bom, body = split_script(script)
            term = _terminator(body)
            trailing = body.endswith("\n")
            try:
                grid = list(csv.reader(io.StringIO(body, newline="")))
            except Exception as exc:
                for j in jobs:
                    csv_fail(j, "csv.reader falhou: %s" % exc)
                continue
            if not grid or not grid[0]:
                for j in jobs:
                    csv_fail(j, "CSV vazio")
                continue
            header, orig = grid[0], [row[:] for row in grid]
            rows_antes, cols_antes = len(grid), len(header)
            touched = set()

            def cindex(j):
                cname = j["col"]
                if cname not in header:
                    raise KeyError("coluna %r inexistente (header=%s)" % (cname, header))
                return header.index(cname)

            def cell_of(j):
                if j["row"] >= len(grid) or j["row"] < 0:
                    raise IndexError("linha %d fora do range (%d)" % (j["row"], len(grid)))
                ci = cindex(j)
                if ci >= len(grid[j["row"]]):
                    raise IndexError("coluna %d inexistente na linha %d" % (ci, j["row"]))
                return ci

            def traduzido(j):
                return bool(j["unit"]) and j["unit"] in trans

            # escolhas: 1 celula (`arg1`, command=choice) = varias opcoes
            # separadas por "|"; o master tem UMA ocorrencia por opcao. O indice
            # da opcao sai do proprio texto (nao existe campo opt_index no
            # master) e a celula e remontada na ordem original.
            opt_cells = defaultdict(list)
            for j in jobs:
                if j["col"] in ("message", "speaker"):
                    continue
                try:
                    ci = cell_of(j)
                except Exception as exc:
                    csv_fail(j, str(exc))
                    continue
                opt_cells[(j["row"], ci)].append(j)

            for (ri, ci), js in sorted(opt_cells.items()):
                js.sort(key=lambda j: int(j["occ"][2:]) if j["occ"][2:].isdigit() else 0)
                opts = orig[ri][ci].split("|")
                novos = list(opts)
                usados = set()
                mudou = False
                for j in js:
                    cand = [i for i, o in enumerate(opts)
                            if o == j["text"] and i not in usados]
                    if not cand:
                        csv_fail(j, "GUARD (escolha): nenhuma opcao livre da celula "
                                    "[%d].%s == text do master (%s)"
                                 % (ri, header[ci], short(j["text"], 80)))
                        continue
                    oi = cand[0]
                    usados.add(oi)
                    if traduzido(j):
                        novos[oi] = trans[j["unit"]]
                        mudou = True
                        feitos.add(j["occ"])
                if mudou:
                    grid[ri][ci] = "|".join(novos)
                    touched.add((ri, ci))

            # message / speaker (celula direta, sem "|")
            for j in jobs:
                if j["col"] not in ("message", "speaker") or not traduzido(j):
                    continue
                try:
                    ci = cell_of(j)
                    atual = grid[j["row"]][ci]
                    if atual != j["text"]:
                        raise ValueError("GUARD divergente: celula=%s master=%s"
                                         % (short(atual, 80), short(j["text"], 80)))
                    grid[j["row"]][ci] = trans[j["unit"]]
                    touched.add((j["row"], ci))
                    feitos.add(j["occ"])
                except Exception as exc:
                    csv_fail(j, str(exc))

            # conferencia: nenhuma celula nao pretendida mudou
            for ri in range(max(len(orig), len(grid))):
                a = orig[ri] if ri < len(orig) else []
                b = grid[ri] if ri < len(grid) else []
                for ci in range(max(len(a), len(b))):
                    va = a[ci] if ci < len(a) else None
                    vb = b[ci] if ci < len(b) else None
                    if va != vb and (ri, ci) not in touched:
                        res["falhas"] += 1
                        falhas_by_file[rel] += 1
                        fail("-", "%s[%d][%d]" % (csvname, ri, ci),
                             "celula nao pretendida mudou: %s -> %s"
                             % (short(va, 80), short(vb, 80)), rel)
            if len(grid) != rows_antes:
                res["falhas"] += 1
                falhas_by_file[rel] += 1
                fail("-", csvname, "linhas mudaram: %d -> %d" % (rows_antes, len(grid)), rel)

            if touched:
                new_script = build_script(bom, reencode_csv(grid, term, trailing))
                script_owner["m_Script"] = new_script
                dirty.add((path_id, "TextAsset"))
                ngrid = list(csv.reader(io.StringIO(split_script(new_script)[1],
                                                    newline="")))
                csvs.append({"file": rel, "csv": csvname, "path_id": path_id,
                             "rows_antes": rows_antes, "rows_depois": len(ngrid),
                             "cols_antes": cols_antes,
                             "cols_depois": len(ngrid[0]) if ngrid else 0,
                             "terminador": repr(term), "bom": bool(bom),
                             "celulas_alteradas": len(touched),
                             "bytes_antes": len(script.encode("utf-8")),
                             "bytes_depois": len(new_script.encode("utf-8"))})
            res["aplicadas"] += len(feitos)
            aplicadas_by_file[rel] += len(feitos)
            # jobs sem traducao ficam intactos (nao aplicados nem falha); jobs
            # com traducao que nao entraram em `feitos` ja foram contados em
            # csv_fail.

        # ------------------------------------------------------- grava
        dst = os.path.join(out, *rel.split("/"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if dirty:
            for (pid, typ) in dirty:
                obj, tt = cache[(pid, typ)]
                if obj is not None and tt is not None:
                    obj.save_typetree(tt)
            data = env.file.save()
            with open(dst, "wb") as fh:
                fh.write(data)
        else:
            shutil.copy2(src_file, dst)

        m2 = md5_file(dst)
        manifest_files.append({"nome": rel, "bytes_antes": size_before,
                               "md5_antes": md_before, "bytes_depois": os.path.getsize(dst),
                               "md5_depois": m2, "modificado": md_before != m2})
        print("  %-24s aplicadas=%-5d falhas=%-4d md5 %s -> %s"
              % (rel, res["aplicadas"], res["falhas"], md_before[:8], m2[:8]))

    # -------------------------------------------------- 5. ocorrencias de arquivos fora do src
    present = {rel for _f, rel in src_files}
    for fname, occs in by_file.items():
        if fname in present:
            continue
        for r in occs:
            if r["unit"] and r["unit"] in trans:
                falhas_by_file[fname] += 1
                fail(r["occ"], r["field"], "arquivo nao presente em --src", fname)

    # -------------------------------------------------- 6. totais
    translaveis = [r for r in master if r["unit"]]
    com_trad = [r for r in translaveis if r["unit"] in trans]
    n_aplicadas = sum(aplicadas_by_file.values())
    n_falhas = len(failures)

    por_arquivo = {}
    for fname in sorted(by_file):
        oc = by_file[fname]
        t = [r for r in oc if r["unit"]]
        ct = [r for r in t if r["unit"] in trans]
        por_arquivo[fname] = {
            "ocorrencias_totais": len(oc),
            "ocorrencias_translaveis": len(t),
            "ocorrencias_com_traducao": len(ct),
            "ocorrencias_puladas": len(t) - len(ct),
            "ocorrencias_aplicadas": aplicadas_by_file.get(fname, 0),
            "ocorrencias_com_falha": falhas_by_file.get(fname, 0),
            "presente_em_src": fname in present,
        }

    manifest = {
        "units_total": len(ids),
        "units_traduzidos": len(trans),
        "units_nao_traduzidos": len(ids) - len(trans),
        "ocorrencias_total": len(master),
        "ocorrencias_translaveis": len(translaveis),
        "ocorrencias_com_traducao": len(com_trad),
        "ocorrencias_aplicadas": n_aplicadas,
        "ocorrencias_puladas": len(translaveis) - len(com_trad),
        "ocorrencias_com_falha": n_falhas,
        "lotes_usados": batch_files,
        "units_extra_fora_de_units_final": extra,
        # snapshot exato das traducoes usadas: validate_patch.py reusa este mapa
        # para nao depender de lotes que continuam chegando durante a validacao
        "translations_used": trans,
        "por_arquivo": por_arquivo,
        "csvs_reencoded": csvs,
        "arquivos": manifest_files,
    }
    with io.open(args.manifest, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
    with io.open(args.failures, "w", encoding="utf-8") as fh:
        json.dump(failures, fh, ensure_ascii=False, indent=2)

    print()
    print("units com traducao         : %d / %d" % (len(trans), len(ids)))
    print("units sem traducao         : %d" % (len(ids) - len(trans)))
    print("ocorrencias translaveis    : %d" % len(translaveis))
    print("ocorrencias com traducao   : %d" % len(com_trad))
    print("ocorrencias aplicadas      : %d" % n_aplicadas)
    print("ocorrencias puladas        : %d (unit sem traducao)"
          % (len(translaveis) - len(com_trad)))
    print("ocorrencias com falha      : %d" % n_falhas)
    print("CSVs re-encodados          : %d" % len(csvs))
    for c in csvs:
        print("   %-16s %-20s %4dx%-3d -> %4dx%-3d  %d celula(s)"
              % (c["csv"], c["file"], c["rows_antes"], c["cols_antes"],
                 c["rows_depois"], c["cols_depois"], c["celulas_alteradas"]))
    print("manifest  -> %s" % args.manifest)
    print("falhas    -> %s" % args.failures)
    return 1 if n_falhas else 0


if __name__ == "__main__":
    sys.exit(main())
