#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""GATE v2 - verificacao INDEPENDENTE do DLL INSTALADO (orientada a SITE).

Nao usa o relatorio do patch: reenumera TODOS os `ldstr` do arquivo que esta
no jogo, resolve o texto no heap #US do proprio arquivo instalado e compara
com o que deveria estar la (traducao do texto original, quando existe).

Metricas de saida (as do pedido):
  sites_total / repointados_lidos / ja_ok / congelados / cjk_com_traducao
  sites_CJK_com_traducao_disponivel   -> TEM de ser 0
  sites_CJK_sem_tratamento            -> TEM de ser 0
  typedef_ok / methoddef_ok, erros, metodos_com_problema

Uso:
  python gate_v2.py --orig dlltest/Assembly-CSharp.orig.dll --installed <jogo>\\
      V_ikusei_Data\\Managed\\Assembly-CSharp.dll [--since "2026-10-19 00:00"]
                         [--json dll_v2_gate.json] [--skip-mtime]
"""
import argparse
import collections
import hashlib
import io
import json
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_KEEP_STDOUT = sys.stdout          # mantem o wrapper antigo vivo (nao fechar o
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',  # buffer)
                              errors='replace', line_buffering=True)
import dnfile
from dncil.cil.body import CilMethodBody
from dncil.clr.token import StringToken

import patch_dll as P
import patch_dll_v2 as P2

HERE = os.path.dirname(os.path.abspath(__file__))
GAME = (r'D:\Segredo\[Ryuugames] RY-RJ01725309 (1)'
        r'\ぱんきじしぇいく ゲーム総集編'
        r'\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-')
DEF_INSTALLED = os.path.join(GAME, 'V_ikusei_Data', 'Managed',
                             'Assembly-CSharp.dll')


def sites_of(path):
    b = open(path, 'rb').read()
    pe = P.PE(b)
    pe.penet = dnfile.dnPE(path)
    sites, falhas = P2.enum_dncil(pe, b)
    return b, pe, sites, falhas


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--orig', default=P2.DEF_ORIG)
    ap.add_argument('--installed', default=DEF_INSTALLED)
    ap.add_argument('--since', default=None,
                    help='ISO "YYYY-MM-DD HH:MM" p/ varredura de mtime')
    ap.add_argument('--json', default=os.path.join(HERE, 'dll_v2_gate.json'))
    ap.add_argument('--extra', default=P2.DEF_EXTRA)
    ap.add_argument('--frozen', default=P2.DEF_FROZEN)
    ap.add_argument('--skip-mtime', action='store_true')
    a = ap.parse_args()

    tr, extra, frozen, _base = P2.load_dicts(extra_path=a.extra,
                                             frozen_path=a.frozen)
    b_orig, pe_orig, sites_orig, falhas_orig = sites_of(a.orig)
    b_new, pe_new, sites_new, falhas_new = sites_of(a.installed)

    us_new = pe_new.penet.net.user_strings
    us_orig = pe_orig.penet.net.user_strings

    if [s['op_off'] for s in sites_orig] != [s['op_off'] for s in sites_new]:
        print('AVISO: conjunto de offsets de site mudou entre original e '
              'instalado (original=%d instalado=%d)'
              % (len(sites_orig), len(sites_new)))
    mapa_orig = {s['op_off']: s for s in sites_orig}

    cats = collections.Counter()
    cjk_com_traducao = []
    cjk_sem_tratamento = []
    erros = []
    metodos_problema = collections.Counter()
    for s in sites_new:
        tok = struct.unpack_from('<I', b_new, s['op_off'])[0]
        idx = tok & 0xFFFFFF
        try:
            got = us_new.get(idx).value
        except Exception as e:
            erros.append(('resolve', s['meth'], s['il'], repr(e)))
            continue
        o = mapa_orig.get(s['op_off'])
        if o is None:
            erros.append(('site sem par no original', s['meth'], s['il'], idx))
            continue
        try:
            src = us_orig.get(o['old_idx']).value
        except Exception as e:
            erros.append(('resolve orig', s['meth'], s['il'], repr(e)))
            continue
        esp = tr.get(src, src)
        if got == esp:
            if src in tr:
                if idx == o['old_idx']:
                    cats['traduzido_inplace'] += 1
                else:
                    cats['traduzido_repointado'] += 1
            elif src in frozen:
                cats['congelado'] += 1
            elif not P2.is_cjk(src):
                cats['sem_cjk'] += 1
            else:
                cats['cjk_sem_tratamento_igual'] += 1
                cjk_sem_tratamento.append((s['meth'], s['il'], src[:30]))
                metodos_problema[s['meth']] += 1
            continue
        erros.append(('texto errado', s['meth'], s['il'], src[:24],
                      esp[:24], got[:24]))
        if P2.is_cjk(got):
            cjk_com_traducao.append((s['meth'], s['il'], src[:24], got[:24]))
            metodos_problema[s['meth']] += 1

    # sites cujo texto INSTALADO (lido no heap do arquivo instalado) ainda tem
    # CJK e cujo texto original tem traducao disponivel  -> TEM de ser 0
    ainda_cjk = []
    for s in sites_new:
        idx = struct.unpack_from('<I', b_new, s['op_off'])[0] & 0xFFFFFF
        try:
            got = us_new.get(idx).value
        except Exception:
            continue
        if not P2.is_cjk(got):
            continue
        o = mapa_orig.get(s['op_off'])
        if o is None:
            continue
        src = us_orig.get(o['old_idx']).value
        if src in tr:
            ainda_cjk.append((s['meth'], s['il'], src[:24], got[:24]))

    to = len(pe_orig.penet.net.mdtables.TypeDef.rows)
    tn = len(pe_new.penet.net.mdtables.TypeDef.rows)
    mo = len(pe_orig.penet.net.mdtables.MethodDef.rows)
    mn = len(pe_new.penet.net.mdtables.MethodDef.rows)

    mtime = []
    if not a.skip_mtime and a.since:
        t0 = time.mktime(time.strptime(a.since, '%Y-%m-%d %H:%M'))
        for root, _d, files in os.walk(os.path.join(GAME, 'V_ikusei_Data')):
            for f in files:
                p = os.path.join(root, f)
                st = os.stat(p)
                if st.st_mtime >= t0:
                    mtime.append((time.strftime('%Y-%m-%d %H:%M:%S',
                                                time.localtime(st.st_mtime)),
                                  st.st_size, os.path.relpath(p, GAME)))

    md5_new = hashlib.md5(b_new).hexdigest().upper()
    print('instalado     : %s  md5=%s  bytes=%d' % (a.installed, md5_new,
                                                   len(b_new)))
    print('original      : %s  md5=%s  bytes=%d'
          % (a.orig, hashlib.md5(b_orig).hexdigest().upper(), len(b_orig)))
    print('sites_total   : %d   (original=%d instalado=%d)'
          % (len(sites_new), len(sites_orig), len(sites_new)))
    print('corpos: falhas de parse original=%d instalado=%d'
          % (len(falhas_orig), len(falhas_new)))
    print('categorias    : %s' % json.dumps(dict(cats), ensure_ascii=False,
                                           sort_keys=True))
    print('erros         : %d' % len(erros))
    for e in erros[:10]:
        print('    ', e)
    print('sites_CJK_com_traducao_disponivel : %d' % len(ainda_cjk))
    for x in ainda_cjk[:10]:
        print('    ', x)
    print('sites_CJK_sem_tratamento          : %d' % len(cjk_sem_tratamento))
    for x in cjk_sem_tratamento[:10]:
        print('    ', x)
    print('metodos_com_problema: %s'
          % json.dumps(dict(metodos_problema), ensure_ascii=False))
    print('tabelas       : TypeDef %d -> %d  MethodDef %d -> %d  %s'
          % (to, tn, mo, mn, 'IDENTICAS' if (to, tn, mo, mn) ==
             (to, to, mo, mo) else 'DIFERENTES'))
    if a.since:
        print('arquivos em V_ikusei_Data com mtime >= %s : %d' % (a.since,
                                                                  len(mtime)))
        for m in mtime:
            print('    %s  %10d  %s' % m)

    ok = (not erros and not ainda_cjk and not cjk_sem_tratamento
          and (to, tn, mo, mn) == (to, to, mo, mo))
    res = dict(installed=a.installed, md5_installed=md5_new,
               md5_orig=hashlib.md5(b_orig).hexdigest().upper(),
               sites_total=len(sites_new), categorias=dict(cats),
               erros=erros[:50], n_erros=len(erros),
               sites_CJK_com_traducao_disponivel=ainda_cjk,
               sites_CJK_sem_tratamento=cjk_sem_tratamento,
               metodos_com_problema=dict(metodos_problema),
               typedef=(to, tn), methoddef=(mo, mn),
               falhas_parse=(len(falhas_orig), len(falhas_new)),
               mtime_since=a.since, mtime=mtime, ok=bool(ok))
    json.dump(res, open(a.json, 'w', encoding='utf-8'), ensure_ascii=False,
              indent=1)
    print()
    print('GATE: %s' % ('PASS' if ok else 'FAIL'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
