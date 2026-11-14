"""Sonda de CENSURA (mosaico) em pastas de jogos adultos — somente leitura.

Objetivo: dar evidencia objetiva sobre se da' para remover a censura por patch,
classificando cada jogo em:

    A  mosaico aplicado em camada separada (textura/sprite/shader/linha de script)
    B  o jogo contem as DUAS variantes (censurada e nao censurada) -> troca de ponteiro
    C  so existe arte censurada -> precisa de arte externa
    sem_sinal  nenhuma evidencia encontrada

Regras de seguranca (nao negociaveis):
  * nada e' aberto em modo de escrita dentro da pasta sondada (so 'rb' / 'r');
  * toda saida vai para <repo>/reports/censorship_probe/;
  * nunca extrai conteudo de .rar/.xp3/.pck: so' le nomes do indice;
  * nao segue symlink/juncao (evita sair da arvore);
  * arquivo maior que --max-bytes (256 MB) entra so' por nome e tamanho.

Uso:
    py -3.14 tools/censorship/probe_censorship.py --root "D:\\Segredo" --only "Nome da pasta"
    py -3.14 tools/censorship/probe_censorship.py --root "D:\\Game" --single
    py -3.14 tools/censorship/probe_censorship.py --root "D:\\Segredo" --dry-run
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import stat
import struct
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

# ---------------------------------------------------------------- constantes

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = REPO_ROOT / "reports" / "censorship_probe"

# tokens por forca (casefold + NFC)
TOKENS_FORTES = ("uncensor", "uncensored", "無修正", "モザイク", "mosaic", "修正パッチ", "unpatched", "demosaic", "デモザイク")
# "mzk" removido: casa com variaveis JS (mzkp_statusWindow) e gera ruido puro
TOKENS_MEDIOS = ("censor", "修正", "規制", "白抜き", "mosaic_off")
TOKENS_FRACOS = ("mask", "隠")
TOKENS_TODOS = TOKENS_FORTES + TOKENS_MEDIOS + TOKENS_FRACOS

# tokens que, achados em NOME de textura/sprite/shader ou script, sugerem caso A
TOKENS_CAMADA = ("mosaic", "モザイク", "修正", "白抜き", "規制")

EXT_TEXTO = {
    ".ks", ".tjs", ".rpy", ".rpyc", ".txt", ".json", ".ini", ".cfg", ".csv",
    ".xml", ".lang", ".yaml", ".yml", ".js", ".rgs", ".rvdata2", ".rxdata",
}
EXT_BINARIO = {".dll", ".assets", ".pck", ".dat", ".bin"}
NOMES_BINARIOS = {"globalgamemanagers", "assembly-csharp.dll"}
EXT_IMAGEM = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".dds", ".tga"}
EXT_AUDIO = {".ogg", ".wav", ".mp3", ".opus", ".m4a", ".flac"}

# pastas/arquivos que entram no inventario mas ficam fora da varredura de conteudo
IGNORE_DIRS = {"__pycache__", ".git", "node_modules", "locales", "swiftshader", ".opencode"}
IGNORE_PREFIX_DIRS = ("_backup",)
IGNORE_SUFFIX_ARQ = (".bak", ".orig")

# paths/arquivos com ruído forte (aplicar ANTES de sinais)
IGNORE_PATH_SUBSTR = [
    "node_modules",
    "monobleedingedge",
    "bepinex\\unity-libs",
    "bepinex/interop",
    "swiftshader",
    ".opencode",
    "__pycache__",
    ".git\\",
    ".git/",
    "locales",
    "engine\\binaries",
    "engine/binaries",
    "engine\\content",
    "engine/content",
]
IGNORE_FILE_NAMES = {"browscap.ini", "browscap.txt"}
IGNORE_FILE_PREFIXES = ("unityengine.", "unity.")
IGNORE_FILE_EXTS = {".pdb"}

SUFIXOS_VARIANTE = (
    "_censored", "_censor", "_c", "_cen", "_mosaic", "_mask", "_mzk",
    "_unc", "_uncensored", "_u",
)

MAX_TEXTO_BYTES = 8 * 1024 * 1024          # 8 MB por arquivo de texto
CHUNK_BIN = 8 * 1024 * 1024                # bloco de varredura binaria
OVERLAP_BIN = 64                           # sobreposicao entre blocos
MAX_CTX = 80                               # bytes de contexto por hit binario
MAX_LINHA = 160                            # chars por linha de texto reportada
MAX_HITS_ARQ = 40                          # hits por arquivo (evita ruido)
MAX_EVIDENCIAS = 500                       # evidencias por jogo
MAX_INDICES = 400                          # arquivos compactados indexados por jogo
MAX_INDICE_BYTES = 64 * 1024 * 1024        # regiao de indice lida (xp3/pck)

RAR_EXE = Path(r"C:\Program Files\WinRAR\UnRAR.exe")
MAGIC_XP3 = b"XP3\r\n \n\x1a\x8b\x67\x01"

CSV_HEADER = [
    "jogo", "engine", "bytes", "arquivos", "imagens", "caso", "confianca",
    "tokens_fortes", "pares_variantes", "indices_nao_lidos", "razao", "subjogos", "variante",
]


# ------------------------------------------------------------------ utilidades

LISTA_NEGRA_PASTAS = {
    ".opencode", "node_modules", "resources", "www", "game", "data", "engine",
    "binaries", "locales", "swiftshader", "monobleedingedge", "bepinex",
    "windows", "linux", "mac", "extracted", "lib", "renpy", "patch", "patches",
    "save", "saves", "bgm", "audio", "img", "images", "js", "css", "fonts",
    "effects", "icon", "icons", "assets", "content", "paks",
}


def _pasta_na_lista_negra(nome: str) -> bool:
    low = nome.casefold()
    if low in LISTA_NEGRA_PASTAS:
        return True
    if low.endswith("_data"):
        return True
    if low.endswith("_patch") or low.startswith("patch") and low != "patch":
        # *_patch* but be careful not to be too broad
        if "_patch" in low:
            return True
    if "patch" in low and low not in ("patchnotes",):  # patches/patch etc already covered
        if low.startswith("patch") or low.endswith("patch") or "_patch" in low:
            return True
    if low.startswith("save"):
        return True
    return False


def _tem_extensao_arquivo_sem_ext(caminho: Path, nome: str) -> bool:
    # arquivos sem extensão podem conter tokens
    if "." in nome:
        return False
    # verificar se é arquivo
    try:
        return caminho.is_file()
    except Exception:
        return False


def _nfc(txt: str) -> str:
    return unicodedata.normalize("NFC", txt).casefold()


_TOKENS_NORM = tuple((t, _nfc(t)) for t in TOKENS_TODOS)


def tokens_em(texto: str) -> list[str]:
    """Tokens presentes no texto (comparacao casefold + NFC)."""
    alvo = _nfc(texto)
    return [bruto for bruto, norm in _TOKENS_NORM if norm in alvo]


def forca_token(token: str) -> str:
    if token in TOKENS_FORTES:
        return "forte"
    if token in TOKENS_MEDIOS:
        return "media"
    return "fraca"


def is_reparse(st) -> bool:
    """Juncao/symlink no Windows (FILE_ATTRIBUTE_REPARSE_POINT)."""
    flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return bool(getattr(st, "st_file_attributes", 0) & flag)


def ascii_ctx(dados: bytes) -> str:
    """Contexto ASCII-safe: mantem 32..126, troca o resto por '.'."""
    return "".join(chr(b) if 32 <= b < 127 else "." for b in dados)


def agora() -> str:
    return time.strftime("%H:%M:%S")


def _safe_print(msg: str) -> None:
    try:
        print(msg)
    except UnicodeEncodeError:  # console cp1252/cp932
        enc = sys.stdout.encoding or "utf-8"
        sys.stdout.write(msg.encode(enc, "replace").decode(enc, "replace") + "\n")


def _safe_write(caminho: Path, texto: str, encoding: str = "utf-8") -> None:
    """Unico ponto de escrita. Recusa qualquer caminho fora de OUT_DIR."""
    destino = caminho.resolve()
    raiz = OUT_DIR.resolve()
    if raiz != destino and raiz not in destino.parents:
        raise RuntimeError(f"escrita bloqueada fora de {raiz}: {destino}")
    destino.parent.mkdir(parents=True, exist_ok=True)
    with destino.open("w", encoding=encoding, errors="replace", newline="") as fh:
        fh.write(texto)


# ---------------------------------------------------------- caminhada unica

def caminhar(jogo: Path, log: list[str]):
    """Uma passada por os.scandir. Devolve inventario, nomes para conteudo etc."""
    inv = {
        "arquivos": 0,
        "bytes": 0,
        "exts": {},
        "imagens": 0,
        "audio": 0,
        "marcadores": {},          # engine-marker -> primeiro caminho relativo
        "conteudo_texto": [],      # (caminho abs, rel, tamanho)
        "conteudo_binario": [],    # (caminho abs, rel, tamanho)
        "indices": [],             # (caminho abs, rel, ext)
        "ignorados": 0,
    }
    imagens_por_dir: dict[str, dict[str, list[str]]] = {}
    pulados = {"symlink": 0, "erro": 0}

    pilha = [(jogo, "")]
    while pilha:
        base, relbase = pilha.pop()
        try:
            entradas = list(os.scandir(base))
        except OSError as exc:
            pulados["erro"] += 1
            log.append(f"pulado\tdir_ilegivel\t{relbase or '.'}\t{exc}")
            continue

        for ent in entradas:
            rel = f"{relbase}/{ent.name}" if relbase else ent.name
            try:
                st = ent.stat(follow_symlinks=False)
            except OSError as exc:
                pulados["erro"] += 1
                log.append(f"pulado\terro_stat\t{rel}\t{exc}")
                continue

            if ent.is_symlink() or is_reparse(st):
                pulados["symlink"] += 1
                log.append(f"pulado\tsymlink_ou_juncao\t{rel}")
                continue

            if stat.S_ISDIR(st.st_mode):
                pilha.append((ent.path, rel))
                continue

            inv["arquivos"] += 1
            inv["bytes"] += st.st_size
            nome_orig = ent.name
            nome = nome_orig.casefold()
            ext = os.path.splitext(nome)[1]
            inv["exts"][ext] = inv["exts"].get(ext, 0) + 1

            _marcador_arquivo(rel, nome_orig.casefold(), ext, inv["marcadores"])

            if ext in EXT_IMAGEM:
                inv["imagens"] += 1
                if not _em_dir_ignorada(rel) and not _ignorado_por_caminho(rel, nome_orig, ext):
                    imagens_por_dir.setdefault(relbase, {})[nome] = None
            elif ext in EXT_AUDIO:
                inv["audio"] += 1

            if _em_dir_ignorada(rel) or nome.endswith(IGNORE_SUFFIX_ARQ) or _ignorado_por_caminho(rel, nome_orig, ext):
                inv["ignorados"] += 1
                continue

            # .pak: marcador, não escanear conteúdo
            if ext == ".pak":
                continue

            if ext in EXT_TEXTO and st.st_size <= MAX_TEXTO_BYTES:
                inv["conteudo_texto"].append((ent.path, rel, st.st_size))
            elif ext in EXT_TEXTO:
                log.append(f"pulado\ttexto_grande\t{rel}\t{st.st_size} bytes")
            elif (ext in EXT_BINARIO or nome in NOMES_BINARIOS):
                inv["conteudo_binario"].append((ent.path, rel, st.st_size))
            if ext in (".xp3", ".rar", ".pck"):
                inv["indices"].append((ent.path, rel, ext))

    inv["imagens_por_dir"] = imagens_por_dir
    inv["pulados"] = pulados
    return inv


def _em_dir_ignorada(rel: str) -> bool:
    partes = rel.replace("\\", "/").split("/")
    for parte in partes[:-1]:
        low = parte.casefold()
        if low in IGNORE_DIRS or low.startswith(IGNORE_PREFIX_DIRS):
            return True
    return False


def _ignorado_por_caminho(rel: str, nome: str, ext: str) -> bool:
    low_rel = rel.replace("\\", "/").casefold()
    low_nome = nome.casefold()
    # substrings
    for s in IGNORE_PATH_SUBSTR:
        if s in low_rel:
            return True
    # arquivos
    if low_nome in IGNORE_FILE_NAMES:
        return True
    if low_nome.startswith(IGNORE_FILE_PREFIXES):
        return True
    if ext in IGNORE_FILE_EXTS:
        return True
    # .ini exceto Config.tjs/Game.ini
    if ext == ".ini" and low_nome not in ("config.tjs", "game.ini"):
        return True
    return False


def _marcador_arquivo(rel: str, nome: str, ext: str, marc: dict) -> None:
    low = rel.replace("\\", "/").casefold()
    if nome == "globalgamemanagers" and "/_data/" in "/" + low:
        marc.setdefault("unity", rel)
    elif nome == "unityplayer.dll":
        marc.setdefault("unity", rel)
    elif ext == ".pck":
        marc.setdefault("godot", rel)
    elif ext == ".xp3":
        marc.setdefault("kirikiri", rel)
    elif nome == "config.tjs":
        marc.setdefault("kirikiri", rel)
    elif ext == ".rpy":
        marc.setdefault("renpy", rel)
    elif ext == ".rpa":
        marc.setdefault("renpy", rel)
    elif ext == ".wolf":
        marc.setdefault("wolf", rel)
    elif ext in (".rvdata2", ".rxdata") and "/data/" in "/" + low:
        marc.setdefault("rpgmaker", rel)
    elif nome == "game.ini":
        marc.setdefault("rpgmaker_ini", rel)
    elif ext == ".json" and "/www/data/" in "/" + low:
        marc.setdefault("rpgmaker_mv", rel)
    # novos
    if nome == "manifest_ufsfiles_win64.txt":
        marc.setdefault("unreal", rel)
    if "engine\\binaries" in low or "engine/binaries" in low:
        marc.setdefault("unreal", rel)
    if ext == ".pak" and ("content\\paks" in low or "content/paks" in low):
        marc.setdefault("unreal", rel)
    if nome == "app.asar" and low.endswith("resources/app.asar"):
        marc.setdefault("electron", rel)
    if nome == "package.json":
        # pode ser electron ou nwjs
        if "resources\\app\\package.json" in low or "resources/app/package.json" in low:
            marc.setdefault("electron", rel)
        elif low.count("/") == 1 or low.count("\\") == 1:  # raiz aproximada
            marc.setdefault("nwjs_pkg", rel)
    if nome == "nw.dll":
        marc.setdefault("nwjs", rel)
    if ext == ".nw":
        marc.setdefault("nwjs", rel)


def detectar_engine(marc: dict) -> tuple[str, str]:
    """(engine, caminho_evidencia) — primeira regra que casar, na ordem pedida."""
    if "unreal" in marc:
        return "unreal", marc["unreal"]
    # renpy/electron antes de nwjs: projetos Ren'Py e Electron trazem package.json
    if "renpy" in marc:
        return "renpy", marc["renpy"]
    if "electron" in marc:
        return "electron", marc["electron"]
    if "nwjs" in marc or ("nwjs_pkg" in marc):
        ev = marc.get("nwjs") or marc.get("nwjs_pkg")
        return "nwjs", ev
    if "installer" in marc:
        return "installer", marc["installer"]
    if "unity" in marc:
        return "unity", marc["unity"]
    if "godot" in marc:
        return "godot", marc["godot"]
    if "kirikiri" in marc:
        return "kirikiri", marc["kirikiri"]
    if "renpy" in marc:
        return "renpy", marc["renpy"]
    if "rpgmaker" in marc and "rpgmaker_ini" in marc:
        return "rpgmaker", marc["rpgmaker"]
    if "wolf" in marc:
        return "wolf", marc["wolf"]
    if "rpgmaker_mv" in marc:
        return "rpgmaker_mv", marc["rpgmaker_mv"]
    return "unknown", ""


# ---------------------------------------------------------- etapa 2: nomes

def scan_nomes(jogo: Path, inv: dict, cap: int) -> list[dict]:
    """Tokens em nomes de arquivo/dir + pares de variantes."""
    evidencias: list[dict] = []
    ignorados_nomes = 0

    def add(tipo: str, sinal: str, caminho: str, detalhe: str) -> None:
        if len(evidencias) < cap:
            evidencias.append({"tipo": tipo, "sinal": sinal,
                               "caminho": caminho, "detalhe": detalhe})

    for (base, _relbase) in _dirs_para_nomes(jogo, inv):
        try:
            entradas = list(os.scandir(base))
        except OSError:
            continue
        for ent in entradas:
            rel = _rel(jogo, ent.path)
            try:
                st = ent.stat(follow_symlinks=False)
            except OSError:
                continue
            if ent.is_symlink() or is_reparse(st):
                continue
            nome_orig = ent.name
            # arquivos sem extensão devem participar
            ext_check = os.path.splitext(nome_orig)[1].casefold()
            if _ignorado_por_caminho(rel, nome_orig, ext_check):
                inv["ignorados"] = inv.get("ignorados", 0) + 1
                continue
            achados = tokens_em(nome_orig)
            if achados:
                for tok in achados:
                    if tok in TOKENS_FRACOS:
                        ignorados_nomes += 1
                        continue  # só contagem agregada
                    detalhe = f"token {forca_token(tok)} em nome de {'dir' if ent.is_dir(follow_symlinks=False) else 'arquivo'}"
                    add("nome", tok, rel, detalhe)
                    # garantir que variante não censurada seja forte
            # também detectar explicitamente arquivos/pastas sem extensão com uncensored
            if "." not in nome_orig and ent.is_file(follow_symlinks=False):
                low_n = nome_orig.casefold()
                if "uncensored" in low_n or "unpatched" in low_n or "無修正" in nome_orig:
                    add("nome", "uncensored" if "uncensored" in low_n else ("unpatched" if "unpatched" in low_n else "無修正"), rel,
                        f"token forte em nome de arquivo sem extensão")
            if ent.is_dir(follow_symlinks=False):
                low_n = nome_orig.casefold()
                if "uncensored" in low_n or "unpatched" in low_n or "japanese_unpatched" in low_n or "無修正" in nome_orig:
                    tok_use = "uncensored" if "uncensored" in low_n else ("unpatched" if "unpatched" in low_n else "無修正")
                    add("nome", tok_use, rel, f"token forte em nome de dir")
    inv["ignorados_nomes_fracos"] = ignorados_nomes

    # pares de variantes (sinal mais forte de caso B)
    pares = []
    for relbase, nomes in inv["imagens_por_dir"].items():
        for nome in nomes:
            ext = os.path.splitext(nome)[1]
            if ext not in EXT_IMAGEM:
                continue
            base_nome = os.path.splitext(nome)[0]
            for sufixo_c in ("_c", "_censored", "_cen", "_m", "_mosaic", "_mask", "_mzk"):
                if base_nome.endswith(sufixo_c) and len(base_nome) > len(sufixo_c):
                    raiz = base_nome[: -len(sufixo_c)]
                    for outro_ext in (ext, ".png", ".jpg"):
                        gemeo = raiz + outro_ext
                        if gemeo in nomes and gemeo != nome:
                            par = tuple(sorted((nome, gemeo)))
                            if par in pares:
                                continue
                            pares.append(par)
                            prefixo = f"{relbase}/" if relbase else ""
                            add("par_variantes", sufixo_c, prefixo + nome,
                                f"gemeo na mesma pasta: {prefixo}{gemeo}")
                            break
                    break
            if pares and pares and ((len(pares) > 0 and pares[-1][0] == nome) or (len(pares) > 0 and pares[-1][1] == nome)):
                continue
            for sufixo in SUFIXOS_VARIANTE:
                if not base_nome.endswith(sufixo) or len(base_nome) <= len(sufixo):
                    continue
                raiz = base_nome[: -len(sufixo)]
                for outro_ext in (ext, ".png", ".jpg"):
                    gemeo = raiz + outro_ext
                    if gemeo in nomes and gemeo != nome:
                        par = tuple(sorted((nome, gemeo)))
                        if par in pares:
                            continue
                        pares.append(par)
                        prefixo = f"{relbase}/" if relbase else ""
                        add("par_variantes", sufixo, prefixo + nome,
                            f"gemeo na mesma pasta: {prefixo}{gemeo}")
                        break
    inv["pares"] = pares
    return evidencias


def _dirs_para_nomes(jogo: Path, inv: dict):
    pilha = [(jogo, "")]
    while pilha:
        base, rel = pilha.pop()
        yield base, rel
        try:
            with os.scandir(base) as it:
                for ent in it:
                    try:
                        st = ent.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if ent.is_symlink() or is_reparse(st):
                        continue
                    if stat.S_ISDIR(st.st_mode):
                        pilha.append((ent.path, _rel(jogo, ent.path)))
        except OSError:
            continue


def _rel(jogo: Path, caminho: str) -> str:
    try:
        return os.path.relpath(caminho, jogo).replace("\\", "/")
    except ValueError:
        return os.path.basename(caminho)


# ------------------------------------------------------- etapa 3: conteudo

def scan_texto(caminho: str, rel: str, add, jogo_raiz: Path = None) -> None:
    try:
        with open(caminho, "rb") as fh:
            bruto = fh.read(MAX_TEXTO_BYTES + 1)
    except OSError as exc:
        add("_log", "pulado", rel, f"erro_leitura: {exc}")
        return
    if len(bruto) > MAX_TEXTO_BYTES:
        add("_log", "pulado", rel, "texto_grande")
        return
    nome = os.path.basename(rel)
    ext = os.path.splitext(nome)[1].casefold()
    # filtro ruido
    low_rel = rel.replace("\\", "/").casefold()
    for s in IGNORE_PATH_SUBSTR:
        if s in low_rel:
            return
    if _ignorado_por_caminho(rel, nome, ext):
        return
    texto = bruto.decode("utf-8", "replace")
    hits = 0
    for n_linha, linha in enumerate(texto.splitlines(), 1):
        achados = tokens_em(linha)
        if not achados:
            continue
        for tok in achados:
            if tok in TOKENS_FRACOS:
                continue
            trecho = linha.strip()[:MAX_LINHA]
            add("texto", tok, f"{rel}:{n_linha}", trecho)
            hits += 1
        if hits >= MAX_HITS_ARQ:
            add("_log", "truncado", f"{rel}:{n_linha}", "max_hits_texto")
            break


def scan_binario(caminho: str, rel: str, max_bytes: int, add) -> None:
    try:
        tam = os.path.getsize(caminho)
    except OSError as exc:
        add("_log", "pulado", rel, f"erro_stat: {exc}")
        return
    nome = os.path.basename(rel)
    ext = os.path.splitext(nome)[1].casefold()
    low_rel = rel.replace("\\", "/").casefold()
    for s in IGNORE_PATH_SUBSTR:
        if s in low_rel:
            return
    if _ignorado_por_caminho(rel, nome, ext):
        return
    # .pak não escanear
    if ext == ".pak":
        return
    if tam > max_bytes:
        add("_log", "pulado", rel, f"binario_grande ({tam} bytes, limite {max_bytes})")
        return

    padroes = []
    for tok in TOKENS_TODOS:
        if tok in TOKENS_FRACOS:
            continue
        padroes.append((tok, "utf-8", tok.encode("utf-8")))
        padroes.append((tok, "utf-16le", tok.encode("utf-16-le")))

    hits = 0
    lidos = 0
    try:
        with open(caminho, "rb") as fh:
            cauda = b""
            base = 0
            while lidos < tam and hits < MAX_HITS_ARQ:
                bloco = fh.read(CHUNK_BIN)
                if not bloco:
                    break
                buf = cauda + bloco
                desloc = base - len(cauda)
                for tok, enc, pat in padroes:
                    ini = 0
                    while True:
                        pos = buf.find(pat, ini)
                        if pos < 0:
                            break
                        off = desloc + pos
                        ctx = buf[pos: pos + MAX_CTX]
                        add("binario", tok, f"{rel}@{off}",
                            f"{enc} off={off} ctx={ascii_ctx(ctx)}")
                        hits += 1
                        ini = pos + 1
                        if hits >= MAX_HITS_ARQ:
                            break
                    if hits >= MAX_HITS_ARQ:
                        break
                base += len(bloco)
                lidos += len(bloco)
                cauda = buf[-OVERLAP_BIN:]
    except OSError as exc:
        add("_log", "pulado", rel, f"erro_leitura: {exc}")
        return
    if hits >= MAX_HITS_ARQ:
        add("_log", "truncado", rel, "max_hits_binario")


# --------------------------------------------- etapa 3.3: indices compactados

def _xp3_varint(buf: bytes, pos: int) -> tuple[int, int]:
    val = 0
    while pos < len(buf):
        b = buf[pos]
        pos += 1
        val = (val << 7) | (b & 0x7F)
        if not b & 0x80:
            return val, pos
    raise ValueError("varint truncado")


def indice_xp3(caminho: str) -> tuple[list[str] | None, str]:
    try:
        with open(caminho, "rb") as fh:
            if fh.read(11) != MAGIC_XP3:
                return None, "header_xp3_invalido"
            raw = fh.read(8)
            if len(raw) < 8:
                return None, "tamanho_declarado_truncado"
            idx_ofs = struct.unpack("<Q", raw)[0]
            fh.seek(0, os.SEEK_END)
            tam = fh.tell()
            if not 11 <= idx_ofs < tam:
                return None, f"offset_indice_invalido={idx_ofs}"
            fh.seek(idx_ofs)
            regiao = fh.read(min(MAX_INDICE_BYTES, tam - idx_ofs))
    except OSError as exc:
        return None, f"erro_leitura={exc}"

    nomes: list[str] = []
    try:
        flag = regiao[0]
        if flag not in (0x01, 0x00):
            raise ValueError(f"flag_indice=0x{flag:02x}")
        tamanho, pos = _xp3_varint(regiao, 1)
        dados = regiao[pos: pos + tamanho]
        if len(dados) < tamanho:
            return None, "indice_truncado"
        offs = 0
        while offs + 8 <= len(dados) and len(nomes) < 200000:
            (entrada,) = struct.unpack_from("<Q", dados, offs)
            offs += 8
            if entrada + 28 > len(dados):
                break
            p = entrada + 28  # flags u32 + size/packed/hash (3x u64)
            while p < len(dados):
                tag = dados[p]
                p += 1
                if tag == 0:
                    break
                ln, p = _xp3_varint(dados, p)
                bloco = dados[p: p + ln]
                p += ln
                if tag == 2:
                    nomes.append(bloco.decode("utf-16-le", "replace").rstrip("\x00"))
        if nomes:
            return nomes, ""
        raise ValueError("nenhum_nome_no_indice")
    except Exception as exc:  # formato exotico: cai no fallback por strings
        texto = regiao.decode("utf-16-le", "replace")
        achados = re.findall(r"[^\x00-\x1f\"<>|?*]{3,200}\.[A-Za-z0-9]{1,8}", texto)
        if achados:
            return sorted(set(achados)), f"indice_parcial(fallback strings): {exc}"
        return None, f"indice_nao_lido: {exc}"


def indice_rar(caminho: str) -> tuple[list[str] | None, str]:
    if not RAR_EXE.exists():
        return None, "unrar_ausente"
    try:
        proc = subprocess.run(
            [str(RAR_EXE), "lb", "-p-", caminho],
            capture_output=True, timeout=60, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f"erro_unrar={exc}"
    if proc.returncode != 0:
        return None, f"unrar_rc={proc.returncode}"
    nomes = [ln for ln in proc.stdout.decode("utf-8", "replace").splitlines() if ln.strip()]
    return nomes, ""


def indice_pck(caminho: str) -> tuple[list[str] | None, str]:
    """Godot .pck: le so' o cabecalho + tabela de paths."""
    try:
        with open(caminho, "rb") as fh:
            bruto = fh.read(min(MAX_INDICE_BYTES, os.path.getsize(caminho)))
    except OSError as exc:
        return None, f"erro_leitura={exc}"

    pos = 0

    def u32() -> int:
        nonlocal pos
        (v,) = struct.unpack_from("<I", bruto, pos)
        pos += 4
        return v

    try:
        if bruto[:4] != b"GDPC":
            return None, "header_pck_invalido"
        pos = 4
        fmt = u32()
        u32()  # major
        u32()  # minor
        u32()  # patch
        u32()  # flags
        struct.unpack_from("<Q", bruto, pos)[0]  # file_base
        pos += 8
        if fmt >= 2:
            pos += 12  # reservado extra do Godot 4.3+
        else:
            pos += 16 * 4
        for _ in range(16):
            ln = u32()
            pos += ln
            pos += (-ln) % 4
        total = u32()
        if total > 2_000_000:
            return None, f"entradas_absurdas={total}"
        nomes = []
        for _ in range(total):
            ln = u32()
            nomes.append(bruto[pos: pos + ln].decode("utf-8", "replace"))
            pos += ln
            pos += 8 + 8 + 16 + 4
        return nomes, ""
    except (struct.error, IndexError):
        pass

    texto = bruto.decode("utf-8", "replace")
    achados = re.findall(r"[A-Za-z0-9_\-./\\]{3,200}\.(?:png|jpg|webp|dds|ogg|wav|json|txt)", texto)
    if achados:
        return sorted(set(achados))[:50000], "indice_parcial(fallback strings)"
    return None, "indice_nao_lido"


def scan_indices(jogo: Path, inv: dict, add, log: list[str]) -> int:
    """Le nomes de .xp3/.rar/.pck. Devolve quantos nao puderam ser lidos."""
    nao_lidos = 0
    for caminho, rel, ext in inv["indices"][:MAX_INDICES]:
        try:
            if ext == ".xp3":
                nomes, motivo = indice_xp3(caminho)
            elif ext == ".rar":
                nomes, motivo = indice_rar(caminho)
            else:
                nomes, motivo = indice_pck(caminho)
        except Exception as exc:  # nunca derruba o run inteiro
            nomes, motivo = None, f"excecao={exc}"
        if nomes is None:
            nao_lidos += 1
            log.append(f"pulado\tindice_nao_lido\t{rel}\t{motivo}")
            add("_log", f"indice_nao_lido\t{rel}", rel, motivo)
            continue
        if motivo:
            log.append(f"parcial\tindice_parcial\t{rel}\t{motivo}")
        for nome in nomes:
            for tok in tokens_em(nome):
                add("indice", tok, rel, nome[:200])
        _pares_de_nomes(nomes, add, rel)
    return nao_lidos


def _pares_de_nomes(nomes: list[str], add, rel: str) -> None:
    """Pares censurada/nao-censurada dentro de um indice (sinal de caso B)."""
    conjunto = {_nfc(n.replace("\\", "/")) for n in nomes}
    for nome in nomes:
        low = _nfc(nome.replace("\\", "/"))
        raiz, ext = os.path.splitext(low)
        if ext not in EXT_IMAGEM:
            continue
        for sufixo in SUFIXOS_VARIANTE:
            if raiz.endswith(sufixo) and len(raiz) > len(sufixo):
                base = raiz[: -len(sufixo)]
                for outro in (ext, ".png", ".jpg"):
                    if base + outro in conjunto:
                        add("par_variantes", sufixo, rel,
                            f"dentro do indice: {nome} <-> {base + outro}")
                        break
                break


# ------------------------------------------------------- etapa 4: decisao

def evidencia_de_biblioteca(caminho: str) -> bool:
    """String de token dentro de biblioteca/engine nao diz nada sobre o jogo."""
    low = str(caminho).replace("\\", "/").casefold()
    for marca in ("system.dll", "mscorlib", "mono.", "xunity", "bepinex",
                  "il2cpp_data/", "global-metadata.dat", "unityengine.",
                  "/plugins/", "node_modules/", "melonthread", "0harmony"):
        if marca in low:
            return True
    return False


def classificar(inv: dict, evidencias: list[dict]) -> tuple[str, str, str, str]:
    tipos = [e for e in evidencias if e["tipo"] != "_log"]
    pares = [e for e in tipos if e["tipo"] == "par_variantes"]
    fortes = [e for e in tipos if forca_token(e["sinal"]) == "forte"
              and not evidencia_de_biblioteca(e.get("caminho", ""))]
    ruido = [e for e in tipos if forca_token(e["sinal"]) == "forte"
             and evidencia_de_biblioteca(e.get("caminho", ""))]
    nomes_fortes = [e for e in fortes if e["tipo"] == "nome"]
    nomes_medios = [e for e in tipos if e["tipo"] == "nome" and forca_token(e["sinal"]) == "media"]
    nomes_fracos = [e for e in tipos if e["tipo"] == "nome" and forca_token(e["sinal"]) == "fraca"]

    variante_path = ""

    # B: as duas variantes existem
    if pares:
        # tentar extrair caminho da variante
        for e in pares:
            if e.get("caminho"):
                variante_path = e.get("caminho")
                break
        return "B", "forte", "pares de variantes encontrados", variante_path
    for e in nomes_fortes:
        sinal = e["sinal"]
        if sinal in ("uncensor", "無修正", "unpatched", "demosaic", "デモザイク", "uncensored"):
            detalhe = e.get("detalhe", "")
            caminho = e.get("caminho", "")
            variante_path = caminho
            if detalhe.find("dir") >= 0 or "japanese_Unpatched" in caminho or "Unpatched" in caminho or "archive_uncensored" in caminho or "uncensored" in caminho.casefold():
                return "B", "forte", f"pasta/arquivo com variante nao censurada: {caminho}", variante_path
            return "B", "forte", f"variante nao censurada em nome: {caminho}", variante_path

    # A: token de camada em nome de textura/sprite/shader
    for e in nomes_fortes:
        if e["sinal"] not in TOKENS_CAMADA:
            continue
        ext = os.path.splitext(e["caminho"].casefold())[1]
        if ext in EXT_IMAGEM or ext in (".shader", ".shadergraph", ".mat"):
            return "A", "forte", f"token {e['sinal']} em imagem/shader: {e['caminho']}", variante_path

    # A: token de camada em nome de script/config de texto
    for e in nomes_fortes:
        if e["sinal"] not in TOKENS_CAMADA:
            continue
        ext = os.path.splitext(e["caminho"].casefold())[1]
        if ext in (".ks", ".tjs", ".rpy", ".json", ".csv", ".cfg"):
            return "A", "media", f"token {e['sinal']} em config/script: {e['caminho']}", variante_path

    # A: token de camada achado dentro de texto/script/binario/indice
    for e in fortes:
        if e["sinal"] in TOKENS_CAMADA and e["tipo"] in ("texto", "binario", "indice"):
            ext = os.path.splitext(e["caminho"].casefold())[1]
            if ext in EXT_BINARIO:
                continue
            if ext in (".js", ".txt"):   # changelog de plugin diz "problema ... 修正"
                continue
            if ext == ".ini" and "browscap" in e["caminho"].casefold():
                continue
            return "A", "fraca", f"token {e['sinal']} em {e['tipo']}: {e['caminho']}", variante_path

    # Hits apenas em biblioteca/plugin: nada conclui sobre a arte do jogo
    if ruido and not fortes and not pares:
        return ("inconclusivo", "fraca",
                f"token apenas em biblioteca/engine: {ruido[0]['caminho']}", variante_path)

    # C: ha' muito CG e nenhum sinal
    if inv["imagens"] > 50 and not fortes and not pares and not nomes_medios:
        return "C", "fraca", f"muitas imagens ({inv['imagens']}) sem sinais", variante_path

    if nomes_fracos or nomes_medios:
        if nomes_medios and not fortes:
            pass
        return "sem_sinal", "fraca", "apenas sinais fracos/agregados ou nenhum forte", variante_path

    return "sem_sinal", "fraca", "sem evidencias relevantes", variante_path


# ---------------------------------------------------------------- pipeline

LISTA_NEGRA_PASTAS = {
    ".opencode", "node_modules", "resources", "www", "game", "data", "engine",
    "binaries", "locales", "swiftshader", "monobleedingedge", "bepinex",
    "windows", "linux", "mac", "extracted", "lib", "renpy", "patch", "patches",
    "save", "saves", "bgm", "audio", "img", "images", "js", "css", "fonts",
    "effects", "icon", "icons", "assets", "content", "paks",
}


def _pasta_na_lista_negra(nome: str) -> bool:
    low = nome.casefold()
    if low in LISTA_NEGRA_PASTAS:
        return True
    if low.endswith("_data"):
        return True
    if "_patch" in low:
        return True
    if low.startswith("patch") or low.endswith("patch"):
        return True
    if low.startswith("save"):
        return True
    return False


def eh_raiz_de_jogo(dirpath: Path) -> bool:
    try:
        if not dirpath.is_dir():
            return False
        entradas = list(os.scandir(dirpath))
    except Exception:
        return False
    for ent in entradas:
        try:
            if ent.is_file(follow_symlinks=False):
                nome = ent.name
                if nome.lower().endswith(".exe"):
                    try:
                        st = ent.stat()
                        if st.st_size > 500 * 1024:
                            return True
                    except Exception:
                        pass
        except Exception:
            continue
    for ent in entradas:
        try:
            if ent.is_file(follow_symlinks=False):
                if ent.name.casefold() == "unityplayer.dll":
                    return True
                if ent.name.casefold() == "globalgamemanagers":
                    parent = Path(ent.path).parent.name.casefold()
                    if parent.endswith("_data"):
                        return True
            if ent.is_dir(follow_symlinks=False):
                if ent.name.casefold().endswith("_data"):
                    try:
                        sub = Path(ent.path) / "globalgamemanagers"
                        if sub.is_file():
                            return True
                    except Exception:
                        pass
        except Exception:
            continue
    for ent in entradas:
        try:
            if ent.is_file(follow_symlinks=False) and ent.name.lower().endswith(".xp3"):
                return True
        except Exception:
            continue
    nomes_low = {e.name.casefold() for e in entradas}
    if "game.ini" in nomes_low:
        for ent in entradas:
            if ent.is_dir(follow_symlinks=False) and ent.name.casefold() == "data":
                return True
    for ent in entradas:
        try:
            if ent.is_file(follow_symlinks=False):
                nl = ent.name.lower()
                if nl == "data.wolf" or nl.endswith(".wolf"):
                    return True
        except Exception:
            continue
    for ent in entradas:
        try:
            if ent.is_file(follow_symlinks=False) and ent.name.lower().endswith(".pck"):
                return True
        except Exception:
            continue
    if "package.json" in nomes_low:
        for ent in entradas:
            if ent.is_dir(follow_symlinks=False) and ent.name.casefold() == "www":
                return True
    if "renpy" in nomes_low and "game" in nomes_low:
        return True
    for ent in entradas:
        try:
            if ent.is_dir(follow_symlinks=False) and ent.name.casefold() == "resources":
                try:
                    asar = Path(ent.path) / "app.asar"
                    if asar.is_file():
                        return True
                except Exception:
                    pass
        except Exception:
            continue
    for ent in entradas:
        try:
            if ent.is_file(follow_symlinks=False):
                nl = ent.name.casefold()
                if nl == "manifest_ufsfiles_win64.txt" or nl == "config.tjs":
                    return True
        except Exception:
            continue
    # Unity com o jogo dentro de subpasta de WRAPPER (ex.: Nao Excluir\One Room\Windows\1room_Data).
    # So wrappers: se qualquer subpasta servisse, um container de jogos (Nao Excluir) viraria "jogo".
    WRAPPERS = ("windows", "windows64", "win64", "linux", "mac", "macos", "build",
                "builds", "bin", "binaries", "x64", "x86", "game", "app")
    for ent in entradas:
        try:
            if ent.is_dir(follow_symlinks=False) and ent.name.casefold() in WRAPPERS:
                for sub in os.scandir(ent.path):
                    try:
                        if sub.is_dir(follow_symlinks=False) and sub.name.casefold().endswith("_data"):
                            if (Path(sub.path) / "globalgamemanagers").is_file():
                                return True
                    except OSError:
                        continue
        except OSError:
            continue
    return False


def _subir_se_nao_for_raiz(dirpath: Path) -> Path:
    try:
        nome = dirpath.name
        if _pasta_na_lista_negra(nome) or nome.casefold() in ("windows", "resources"):
            pai = dirpath.parent
            if pai == dirpath:
                return dirpath
            if eh_raiz_de_jogo(pai):
                return pai
            avo = pai.parent
            if avo != pai and eh_raiz_de_jogo(avo):
                return avo
            if eh_raiz_de_jogo(pai):
                return pai
            return pai
        if eh_raiz_de_jogo(dirpath):
            return dirpath
        pai = dirpath.parent
        if pai == dirpath:
            return dirpath
        if not eh_raiz_de_jogo(pai):
            avo = pai.parent
            if avo != pai and eh_raiz_de_jogo(avo):
                return avo
            return pai
        else:
            return pai
    except Exception:
        return dirpath


def _tem_marcador_engine_no_dir(d: Path) -> bool:
    try:
        for ent in os.scandir(d):
            try:
                if ent.is_dir(follow_symlinks=False):
                    nm = ent.name.casefold()
                    if nm == "engine":
                        # procurar Binaries ou Paks
                        eng = Path(ent.path)
                        for sub in os.scandir(eng):
                            if sub.is_dir(follow_symlinks=False) and sub.name.casefold() == "binaries":
                                return True
                        for root, dirs, files in os.walk(eng):
                            if "paks" in root.casefold() and "content" in root.casefold():
                                return True
                    continue
                if ent.is_file(follow_symlinks=False):
                    nm = ent.name.casefold()
                    if nm == "manifest_ufsfiles_win64.txt":
                        return True
                    if nm == "app.asar":
                        return True
                    if nm == "nw.dll":
                        return True
                    if nm == "package.json":
                        return True
                    if nm.endswith(".pak"):
                        # checar se content/paks
                        low = str(ent.path).casefold()
                        if "content/paks" in low:
                            return True
            except OSError:
                continue
    except OSError:
        pass
    return False


def _descobrir_subjogos(raiz_topo: Path) -> list[Path]:
    subs = []
    try:
        # Se a própria pasta topo já é raiz de jogo, não descer nela
        if eh_raiz_de_jogo(raiz_topo):
            return []
        candidatos = []
        for p in raiz_topo.iterdir():
            if p.is_dir() and not p.is_symlink():
                nm = p.name
                if _pasta_na_lista_negra(nm) or nm.casefold() in ("windows", "resources"):
                    ajustado = _subir_se_nao_for_raiz(p)
                    # se ajustado é raiz válida e diferente do topo, pode ser o jogo
                    if eh_raiz_de_jogo(ajustado) and ajustado.resolve() != raiz_topo.resolve():
                        subs.append(ajustado)
                    continue
                candidatos.append(p)
        # checar nível 1
        for c in candidatos:
            if _pasta_na_lista_negra(c.name) or c.name.casefold() in ("windows", "resources"):
                ajustado = _subir_se_nao_for_raiz(c)
                if eh_raiz_de_jogo(ajustado):
                    subs.append(ajustado)
                continue
            if eh_raiz_de_jogo(c):
                subs.append(c)
                continue
            # nível 2
            try:
                for p2 in c.iterdir():
                    if p2.is_dir() and not p2.is_symlink():
                        nm2 = p2.name
                        if _pasta_na_lista_negra(nm2) or nm2.casefold() in ("windows", "resources"):
                            ajustado = _subir_se_nao_for_raiz(p2)
                            if eh_raiz_de_jogo(ajustado):
                                subs.append(ajustado)
                            continue
                        if eh_raiz_de_jogo(p2):
                            subs.append(p2)
            except OSError:
                pass
        # nivel 3
        for c in candidatos:
            try:
                for p2 in c.iterdir():
                    if not p2.is_dir() or p2.is_symlink():
                        continue
                    if _pasta_na_lista_negra(p2.name) or p2.name.casefold() in ("windows", "resources"):
                        ajustado = _subir_se_nao_for_raiz(p2)
                        if eh_raiz_de_jogo(ajustado):
                            subs.append(ajustado)
                        continue
                    for p3 in p2.iterdir():
                        if p3.is_dir() and not p3.is_symlink():
                            nm3 = p3.name
                            if _pasta_na_lista_negra(nm3) or nm3.casefold() in ("windows", "resources"):
                                ajustado = _subir_se_nao_for_raiz(p3)
                                if eh_raiz_de_jogo(ajustado):
                                    subs.append(ajustado)
                                continue
                            if eh_raiz_de_jogo(p3):
                                subs.append(p3)
            except OSError:
                pass
    except OSError:
        pass
    unicos = []
    vistos = set()
    for s in subs:
        try:
            key = str(s.resolve()).casefold()
        except Exception:
            key = str(s).casefold()
        if key in vistos:
            continue
        vistos.add(key)
        unicos.append(s)
    return unicos


def sondar(jogo: Path, args, log: list[str], nome_exibicao: str = None) -> dict:
    t0 = time.perf_counter()
    inv = caminhar(jogo, log)
    t_inv = time.perf_counter() - t0

    engine, engine_ev = detectar_engine(inv["marcadores"])
    # se unknown, tentar detectar por arquivo grande unico .exe
    if engine == "unknown":
        try:
            for ent in os.scandir(jogo):
                if ent.is_file() and ent.name.lower().endswith(".exe"):
                    try:
                        st = ent.stat()
                        if st.st_size > 300 * 1024 * 1024:
                            inv["marcadores"]["installer"] = ent.path
                            engine, engine_ev = "installer", ent.path
                            break
                    except OSError:
                        pass
        except OSError:
            pass

    t1 = time.perf_counter()
    evidencias = scan_nomes(jogo, inv, MAX_EVIDENCIAS)
    t_nome = time.perf_counter() - t1

    t2 = time.perf_counter()
    nao_lidos = 0
    if not args.dry_run:
        def add(tipo: str, sinal: str, caminho: str, detalhe: str = "") -> None:
            if len(evidencias) < MAX_EVIDENCIAS:
                evidencias.append({"tipo": tipo, "sinal": sinal,
                                   "caminho": caminho, "detalhe": detalhe})

        for caminho, rel, _tam in inv["conteudo_texto"]:
            scan_texto(caminho, rel, add)
        for caminho, rel, _tam in inv["conteudo_binario"]:
            scan_binario(caminho, rel, args.max_bytes, add)
        # cabeçalho+cauda para installer
        if engine == "installer" and engine_ev:
            try:
                p = Path(engine_ev)
                tam = p.stat().st_size
                with p.open("rb") as fh:
                    cab = fh.read(32 * 1024 * 1024)
                    if tam > 64 * 1024 * 1024:
                        fh.seek(max(0, tam - 32 * 1024 * 1024))
                        rab = fh.read(32 * 1024 * 1024)
                    else:
                        rab = b""
                dados = cab + rab
                for sig, nome in [(b"Inno Setup", "inno"), (b"UnityPlayer", "unity"), (b"Electron", "electron"), (b"NW.js", "nwjs"), (b"RPG Maker", "rpgmaker")]:
                    if sig in dados:
                        log.append(f"marcador\texe_header_tail\t{p.name}\t{nome}")
                for tok in TOKENS_TODOS:
                    if tok in TOKENS_FRACOS:
                        continue
                    if tok.encode("utf-8") in dados or tok.encode("utf-16-le") in dados:
                        log.append(f"marcador\texe_token\t{p.name}\t{tok}")
            except OSError as exc:
                log.append(f"pulado\texe_scan\t{p.name}\t{exc}")
        nao_lidos = scan_indices(jogo, inv, add, log)
        if len(evidencias) >= MAX_EVIDENCIAS:
            log.append(f"truncado\tevidencias\t{jogo.name}\tlimite {MAX_EVIDENCIAS}")
    t_conteudo = time.perf_counter() - t2

    # injetar evidência se pasta tem variante não censurada
    nome_check = (nome_exibicao or jogo.name).replace("\\", "/")
    for tok in ("unpatched", "uncensored", "無修正", "uncensor"):
        if tok.casefold() in nome_check.casefold():
            # procurar se já tem
            ja = False
            for e in evidencias:
                if e.get("tipo") == "nome" and tok.casefold() in str(e.get("sinal", "")).casefold():
                    ja = True
                    break
            if not ja:
                evidencias.append({"tipo": "nome", "sinal": "uncensored" if "uncensored" in tok.casefold() or tok == "unpatched" else tok, "caminho": nome_check, "detalhe": "token forte em nome de dir"})
            break
    # também procurar arquivos sem extensão como archive_uncensored
    try:
        for ent in os.scandir(jogo):
            if ent.is_file(follow_symlinks=False):
                nlow = ent.name.casefold()
                if "uncensored" in nlow or "unpatched" in nlow:
                    ja = False
                    for e in evidencias:
                        if "uncensored" in str(e.get("sinal","")).casefold() or "unpatched" in str(e.get("sinal","")).casefold():
                            ja = True
                            break
                    if not ja:
                        evidencias.append({"tipo": "nome", "sinal": "uncensored", "caminho": ent.name, "detalhe": "arquivo sem extensão com variante nao censurada"})
    except Exception:
        pass

    caso, confianca, razao, variante_path = classificar(inv, evidencias)
    resumo = {
        "jogo": nome_exibicao or jogo.name,
        "engine": engine,
        "engine_ev": engine_ev,
        "bytes": inv["bytes"],
        "arquivos": inv["arquivos"],
        "imagens": inv["imagens"],
        "caso": caso,
        "confianca": confianca,
        "tokens_fortes": sum(1 for e in evidencias
                             if e["tipo"] == "nome" and forca_token(e["sinal"]) == "forte"),
        "pares": len(inv.get("pares", [])),
        "indices_nao_lidos": nao_lidos,
        "exts": inv["exts"],
        "evidencias": evidencias[:40],
        "tempos": {"inventario": t_inv, "nomes": t_nome, "conteudo": t_conteudo},
        "pulados": inv["pulados"],
        "ignorados": inv["ignorados"],
        "razao": razao,
        "subjogos": 0,
        "variante": variante_path,
    }
    return resumo


# ------------------------------------------------------------------ saidas

def escrever_saidas(resultados: list[dict], log: list[str], args) -> None:
    linhas_csv = []
    jsonl = []
    md = []
    for r in resultados:
        linhas_csv.append([
            r["jogo"], r["engine"], r["bytes"], r["arquivos"], r["imagens"],
            r["caso"], r["confianca"], r["tokens_fortes"], r["pares"],
            r["indices_nao_lidos"], r.get("razao", ""), r.get("subjogos", 0), r.get("variante", ""),
        ])
        for e in r["evidencias"]:
            jsonl.append(json.dumps({
                "jogo": r["jogo"], "caso": r["caso"], "tipo": e["tipo"],
                "sinal": e["sinal"], "caminho": e["caminho"],
                "detalhe": e.get("detalhe", ""),
            }, ensure_ascii=False))
        md.append(_md_jogo(r))

    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(CSV_HEADER)
    writer.writerows(linhas_csv)
    _safe_write(OUT_DIR / "summary.csv", out.getvalue(), encoding="utf-8-sig")

    _safe_write(OUT_DIR / "signals.jsonl",
                "\n".join(jsonl) + ("\n" if jsonl else ""), encoding="utf-8")

    cab = [
        "# Sonda de censura (mosaico)",
        "",
        f"- raiz: `{args.root}`",
        f"- modo: {'dry-run (sem conteudo)' if args.dry_run else 'completo'}",
        f"- limite por arquivo: {args.max_bytes} bytes",
        f"- jogos sondados: {len(resultados)}",
        "",
        "| jogo | engine | arquivos | bytes | imagens | caso | confianca | fortes | pares | indices nao lidos | razao | subjogos |",
        "|---|---|---:|---:|---:|:--:|:--:|---:|---:|---:|---|---:|",
    ]
    for r in resultados:
        cab.append(
            f"| {r['jogo']} | {r['engine']} | {r['arquivos']} | {r['bytes']} | "
            f"{r['imagens']} | {r['caso']} | {r['confianca']} | {r['tokens_fortes']} | "
            f"{r['pares']} | {r['indices_nao_lidos']} | {r.get('razao','')} | {r.get('subjogos',0)} |"
        )
    cab += ["", "## Detalhe por jogo", ""]
    rodape = [
        "",
        "## Limitacoes",
        "",
        "- A sondagem e' **heuristica**: nome e bytes nao provam como o jogo monta a cena.",
        "- `.rar/.xp3/.pck` sao lidos **so' pelo indice**; conteudo interno nao e' extraido.",
        "- Arquivos acima do limite entram apenas por nome e tamanho.",
        "- `_backup*`, `__pycache__`, `.git`, `node_modules`, `*.bak`, `*.orig` ficam fora da",
        "  varredura de conteudo (contam no inventario).",
        "- Caso C significa *ausencia de evidencia de camada separada*, nao prova de arte unica.",
        "",
        "## Log da execucao",
        "",
    ]
    for linha in log[:2000]:
        rodape.append(f"- `{linha}`")
    if len(log) > 2000:
        rodape.append(f"- ... ({len(log) - 2000} linhas cortadas, ver probe.log)")
    _safe_write(OUT_DIR / "summary.md", "\n".join(cab) + "\n".join(md) + "\n".join(rodape) + "\n",
                encoding="utf-8")

    _safe_write(OUT_DIR / "probe.log", "\n".join(log) + ("\n" if log else ""), encoding="utf-8")


def _md_jogo(r: dict) -> str:
    t = r["tempos"]
    linhas = [
        f"### {r['jogo']} — caso **{r['caso']}** ({r['confianca']})",
        "",
        f"- engine: `{r['engine']}`" + (f" (evidencia: `{r['engine_ev']}`)" if r["engine_ev"] else ""),
        f"- inventario: {r['arquivos']} arquivos, {r['bytes']} bytes, {r['imagens']} imagens",
        f"- tempos: inventario {t['inventario']:.2f}s, nomes {t['nomes']:.2f}s, "
        f"conteudo {t['conteudo']:.2f}s",
        f"- pulados: symlink/juncao {r['pulados']['symlink']}, erro {r['pulados']['erro']}, "
        f"conteudo ignorado {r['ignorados']}",
        "",
    ]
    top = [e for e in r["evidencias"] if e["tipo"] != "_log"][:5]
    if top:
        linhas.append("Top evidencias:")
        for e in top:
            det = f" — {e['detalhe']}" if e.get("detalhe") else ""
            linhas.append(f"- `{e['tipo']}` / `{e['sinal']}`: `{e['caminho']}`{det}")
    else:
        linhas.append("Top evidencias: nenhuma.")
    linhas.append("")
    return "\n".join(linhas)


# -------------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Sonda de censura (mosaico) em pastas de jogos — somente leitura.")
    ap.add_argument("--root", required=True, help="pasta de um jogo ou raiz com varios jogos")
    ap.add_argument("--single", action="store_true", help="--root e' o proprio jogo")
    ap.add_argument("--only", default=None, help="processa so' o filho com este nome")
    ap.add_argument("--dry-run", action="store_true", help="so' inventario + nomes")
    ap.add_argument("--max-bytes", type=int, default=268435456,
                    help="limite de leitura por arquivo binario (default 256 MB)")
    args = ap.parse_args(argv)

    raiz = Path(args.root).expanduser()
    if not raiz.is_dir():
        _safe_print(f"erro: {raiz} nao e' diretorio")
        return 2

    log: list[str] = []
    resultados = []
    t0 = time.perf_counter()

    if args.single:
        jogos = [raiz]
        for jogo in jogos:
            _safe_print(f"[{agora()}] sondando: {jogo.name}")
            r = sondar(jogo, args, log)
            resultados.append(r)
            _safe_print(f"  engine={r['engine']} arquivos={r['arquivos']} "
                        f"imagens={r['imagens']} bytes={r['bytes']}")
            _safe_print(f"  caso={r['caso']} confianca={r['confianca']} "
                        f"fortes={r['tokens_fortes']} pares={r['pares']} "
                        f"({sum(r['tempos'].values()):.2f}s)")
            for e in [x for x in r["evidencias"] if x["tipo"] != "_log"][:5]:
                _safe_print(f"    - {e['tipo']}/{e['sinal']}: {e['caminho']}")
        escrever_saidas(resultados, log, args)
        _safe_print(f"pronto em {time.perf_counter() - t0:.2f}s -> {OUT_DIR}")
        return 0

    # raiz com varios jogos
    try:
        topo_lista = sorted(p for p in raiz.iterdir()
                            if p.is_dir() and not p.is_symlink())
    except OSError as exc:
        _safe_print(f"erro ao listar {raiz}: {exc}")
        return 2

    if args.only:
        topo_lista = [p for p in topo_lista if p.name == args.only or str(p) == args.only]
        if not topo_lista:
            _safe_print(f"erro: --only '{args.only}' nao encontrado em {raiz}")
            return 2

    processados = []
    for topo in topo_lista:
        # nunca considerar raiz de jogo pasta negra
        if _pasta_na_lista_negra(topo.name):
            continue
        # se topo já é raiz de jogo, sondar topo (não descer)
        if eh_raiz_de_jogo(topo):
            try:
                nome_exib = os.path.relpath(topo, raiz).replace("\\", "/")
            except Exception:
                nome_exib = topo.name
            if nome_exib == ".":
                nome_exib = topo.name
            _safe_print(f"[{agora()}] sondando: {nome_exib}")
            r = sondar(topo, args, log, nome_exibicao=nome_exib)
            r["subjogos"] = 0
            processados.append(r)
            _safe_print(f"  engine={r['engine']} arquivos={r['arquivos']} "
                        f"imagens={r['imagens']} bytes={r['bytes']}")
            _safe_print(f"  caso={r['caso']} confianca={r['confianca']} "
                        f"fortes={r['tokens_fortes']} pares={r['pares']} "
                        f"({sum(r['tempos'].values()):.2f}s)")
            for e in [x for x in r["evidencias"] if x["tipo"] != "_log"][:5]:
                _safe_print(f"    - {e['tipo']}/{e['sinal']}: {e['caminho']}")
            continue
        subs = _descobrir_subjogos(topo)
        if subs:
            log.append(f"info\tsubjogos_detectados\t{topo.name}\t{len(subs)}")
            for s in subs:
                try:
                    nome_exib = os.path.relpath(s, raiz).replace("\\", "/")
                except Exception:
                    nome_exib = f"{topo.name}/{s.name}"
                if nome_exib == "." or nome_exib == "":
                    nome_exib = s.name
                _safe_print(f"[{agora()}] sondando: {nome_exib}")
                r = sondar(s, args, log, nome_exibicao=nome_exib)
                r["subjogos"] = len(subs)
                processados.append(r)
                _safe_print(f"  engine={r['engine']} arquivos={r['arquivos']} "
                            f"imagens={r['imagens']} bytes={r['bytes']}")
                _safe_print(f"  caso={r['caso']} confianca={r['confianca']} "
                            f"fortes={r['tokens_fortes']} pares={r['pares']} "
                            f"({sum(r['tempos'].values()):.2f}s)")
                for e in [x for x in r["evidencias"] if x["tipo"] != "_log"][:5]:
                    _safe_print(f"    - {e['tipo']}/{e['sinal']}: {e['caminho']}")
        else:
            encontrados = []
            try:
                for p in topo.iterdir():
                    if not p.is_dir() or p.is_symlink():
                        continue
                    nm = p.name
                    if _pasta_na_lista_negra(nm) or nm.casefold() in ("windows", "resources"):
                        ajustado = _subir_se_nao_for_raiz(p)
                        if eh_raiz_de_jogo(ajustado) and ajustado != p:  # pai
                            encontrados.append(ajustado)
                        continue
                    if eh_raiz_de_jogo(p):
                        encontrados.append(p)
                if not encontrados:
                    for p in topo.iterdir():
                        if not p.is_dir() or p.is_symlink():
                            continue
                        try:
                            for p2 in p.iterdir():
                                if not p2.is_dir() or p2.is_symlink():
                                    continue
                                nm2 = p2.name
                                if _pasta_na_lista_negra(nm2) or nm2.casefold() in ("windows", "resources", "windows",):
                                    ajustado = _subir_se_nao_for_raiz(p2)
                                    if eh_raiz_de_jogo(ajustado):
                                        encontrados.append(ajustado)
                                    continue
                                if eh_raiz_de_jogo(p2):
                                    encontrados.append(p2)
                        except Exception:
                            pass
            except Exception:
                pass
            unicos_f = []
            vistos_f = set()
            for x in encontrados:
                k = str(x.resolve()).casefold()
                if k in vistos_f:
                    continue
                vistos_f.add(k)
                unicos_f.append(x)
            if unicos_f:
                log.append(f"info\tsubjogos_detectados\t{topo.name}\t{len(unicos_f)}")
                for s in unicos_f:
                    try:
                        nome_exib = os.path.relpath(s, raiz).replace("\\", "/")
                    except Exception:
                        nome_exib = f"{topo.name}/{s.name}"
                    if nome_exib == "." or nome_exib == "":
                        nome_exib = s.name
                    _safe_print(f"[{agora()}] sondando: {nome_exib}")
                    r = sondar(s, args, log, nome_exibicao=nome_exib)
                    r["subjogos"] = len(unicos_f)
                    processados.append(r)
                    _safe_print(f"  engine={r['engine']} arquivos={r['arquivos']} "
                                f"imagens={r['imagens']} bytes={r['bytes']}")
                    _safe_print(f"  caso={r['caso']} confianca={r['confianca']} "
                                f"fortes={r['tokens_fortes']} pares={r['pares']} "
                                f"({sum(r['tempos'].values()):.2f}s)")
                    for e in [x for x in r["evidencias"] if x["tipo"] != "_log"][:5]:
                        _safe_print(f"    - {e['tipo']}/{e['sinal']}: {e['caminho']}")
                continue
            log.append(f"info\tignorado_sem_raiz\t{topo.name}")
            continue

    escrever_saidas(processados, log, args)
    _safe_print(f"pronto em {time.perf_counter() - t0:.2f}s -> {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
