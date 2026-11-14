#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""PARTE 6 (v2) - patch da Assembly-CSharp.dll ORIENTADO A SITE.

Diferencas em relacao ao patch_dll.py da PARTE 4 (que fica INTACTO):
  * decide por SITE: para cada instrucao `ldstr` do assembly, resolve o texto
    no heap #US original e classifica (traduzir / congelado / log / nada);
    o operando e reapontado sempre que a entrada de origem muda de lugar;
  * dicionario extra `dll_translations_v2_extra.json` (3 literais de pontuacao
    de display que ficaram fora do dicionario da PARTE 3);
  * DUAS enumeracoes independentes de sites (dncil por MethodDef + varredura
    crua do IL procurando `0x72` + token valido) e fail-hard quando um site
    aponta para um offset que nao e inicio de entrada do #US;
  * relatorio com sites_total / repointados / ja_ok / congelados / por metodo e
    auto-checagem de bytes alterados fora das regioes previstas.

Tecnica de escrita identica a que ja funciona no jogo:
  o metadata inteiro e copiado para o fim da secao `.reloc` e o
  `MetaData.Rva`/`Size` do CLI header apontam para la; as entradas novas do
  #US sao anexadas logo apos o fim do #Blob (offset heap-relativo `us_tail`).

Uso:
  python patch_dll_v2.py --in <orig> --out <patched> [--report r.json]
  python patch_dll_v2.py --verify <patched> --orig <orig>
  python patch_dll_v2.py --selftest          (idempotencia + guarda + diff)
"""
import argparse
import collections
import hashlib
import io
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_KEEP_STDOUT = sys.stdout          # mantem o wrapper antigo vivo (nao fechar o
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',  # buffer)
                              errors='replace', line_buffering=True)
import dnfile
from dncil.cil.body import CilMethodBody
from dncil.clr.token import StringToken

import patch_dll as P

HERE = os.path.dirname(os.path.abspath(__file__))
DEF_ORIG = os.path.join(HERE, 'dlltest', 'Assembly-CSharp.orig.dll')
DEF_TR = os.path.join(HERE, 'dll_translations.json')
DEF_EXTRA = os.path.join(HERE, 'dll_translations_v2_extra.json')
DEF_FROZEN = os.path.join(HERE, 'dll_frozen.json')


def is_cjk(s):
    return any('\u3000' <= c <= '\u9fff' or '\uff00' <= c <= '\uffef'
               for c in s)


def load_dicts(tr_path=DEF_TR, extra_path=DEF_EXTRA, frozen_path=DEF_FROZEN):
    tr = json.load(open(tr_path, encoding='utf-8'))['translations']
    extra = {}
    if os.path.exists(extra_path):
        extra = json.load(open(extra_path, encoding='utf-8'))['translations']
    frozen = set()
    if os.path.exists(frozen_path):
        frozen = {e['text'] for e in json.load(
            open(frozen_path, encoding='utf-8'))['frozen']}
    merged = dict(tr)
    for k, v in extra.items():
        if k in merged:
            raise AssertionError('extra duplica chave do dicionario: %r' % k)
        merged[k] = v
    return merged, extra, frozen, tr


# --------------------------------------------------------------- sites
def enum_dncil(pe, buf):
    """Todos os `ldstr` do assembly lendo a tabela MethodDef (nao TypeDef).

    -> (sites, falhas); site = dict(op_off, old_idx, meth, il)
    """
    sites = []
    falhas = []
    rows = list(pe.penet.net.mdtables.MethodDef.rows)
    owner = {}
    for t in pe.penet.net.mdtables.TypeDef:
        for md in (t.MethodList or []):
            owner[int(md.row_index) + 1] = str(t.TypeName)
    vistos = set()
    for rid, m in enumerate(rows, start=1):
        rva = getattr(m, 'Rva', 0) or 0
        if not rva or rva in vistos:
            continue
        vistos.add(rva)
        off = pe.r2o(rva)
        if off is None:
            falhas.append((rid, str(m.Name), rva, 'rva fora das secoes'))
            continue
        try:
            insns = list(CilMethodBody(P._R(buf, off)).instructions)
        except Exception as e:
            falhas.append((rid, str(m.Name), rva, repr(e)))
            continue
        for ins in insns:
            if ins.opcode is None or ins.opcode.name != 'ldstr':
                continue
            if not isinstance(ins.operand, StringToken):
                continue
            op = off + ins.offset
            if op + 5 > len(buf) or buf[op] != 0x72:
                raise AssertionError('ldstr sem opcode 0x72 em %#x' % op)
            sites.append(dict(op_off=op + 1,
                              old_idx=int(ins.operand.value) & 0xFFFFFF,
                              meth='%s.%s' % (owner.get(rid, '?'), m.Name),
                              il=ins.offset))
    return sites, falhas


def enum_raw(pe, buf, valid_offsets):
    """Varredura crua (independente do dncil) do IL de cada MethodDef.

    Le o method header na mao (tiny/fat), pega o intervalo de codigo IL e
    procura o byte 0x72 cujo token aponta para inicio de entrada do #US.
    """
    out = []
    for rid, m in enumerate(pe.penet.net.mdtables.MethodDef.rows, start=1):
        rva = getattr(m, 'Rva', 0) or 0
        if not rva:
            continue
        o = pe.r2o(rva)
        if o is None or o + 1 >= len(buf):
            continue
        b0 = buf[o]
        if (b0 & 3) == 2:                      # tiny header
            size = b0 >> 2
            code = o + 1
        elif (b0 & 3) == 3:                    # fat header
            flags = b0 | (buf[o + 1] << 8)
            hdr = ((flags >> 12) & 0xF) * 4
            size = struct.unpack_from('<I', buf, o + 4)[0]
            code = o + hdr
        else:
            continue
        end = min(len(buf), code + size)
        i = code
        while True:
            j = buf.find(b'\x72', i, end)
            if j < 0:
                break
            if j + 5 <= end:
                tok = struct.unpack_from('<I', buf, j + 1)[0]
                if (tok & 0xFFFFFF) in valid_offsets:
                    out.append((j + 1, tok & 0xFFFFFF, rid))
            i = j + 1
    return out


# --------------------------------------------------------------- patch
def patch_v2(in_path, out_path, translations, frozen, extra_keys=(),
             report_path=None):
    orig = open(in_path, 'rb').read()
    buf = bytearray(orig)
    pe = P.PE(buf)
    pe.penet = dnfile.dnPE(in_path)
    if pe.md_rva != P.ORIG_MD_RVA or pe.streams['#US']['off'] != P.ORIG_US_OFF:
        raise SystemExit(
            'ERRO: MetaData.Rva=%#x / #US.Offset=%#x (esperado %#x / %#x). '
            'Este arquivo ja foi patchado ou nao e o original. '
            'Nada foi escrito.' % (pe.md_rva, pe.streams['#US']['off'],
                                   P.ORIG_MD_RVA, P.ORIG_US_OFF))

    us_file, us_off, us_size = pe.us()
    heap = bytes(buf[us_file:us_file + us_size])
    entries = P.parse_us(heap)
    entry_text = {o: t for o, t, _ in entries}
    entry_alloc = {o: a for o, _, a in entries}
    if len(entry_text) != len(entries):
        raise AssertionError('offsets de entrada duplicados no #US')

    # ---- sites: duas enumeracoes independentes ---------------------------
    sites, falhas = enum_dncil(pe, buf)
    raw = enum_raw(pe, buf, set(entry_text))
    set_dncil = {(s['op_off'], s['old_idx']) for s in sites}
    set_raw = {(o, i) for o, i, _ in raw}
    so_raw = sorted(set_raw - set_dncil)
    so_dncil = sorted(set_dncil - set_raw)

    # todo site tem de cair em INICIO de entrada do #US
    fora = [s for s in sites if s['old_idx'] not in entry_text]
    if fora:
        raise AssertionError(
            'site aponta para offset que nao e inicio de entrada no #US: %r'
            % fora[:5])

    # ---- plano por ENTRADA, decisao por SITE ----------------------------
    us_tail = pe.md_size - us_off
    if us_tail < us_size:
        raise AssertionError('us_tail(%#x) < us_size(%#x)' % (us_tail, us_size))

    md_new = bytearray(buf[pe.md_off:pe.md_off + pe.md_size])
    appended = bytearray()
    index_map = {}
    inplace_ranges = []
    per_string = {}
    tech = collections.Counter()

    def planeja(off):
        """Decide a tecnica de UMA entrada (idempotente)."""
        if off in index_map:
            return index_map[off], per_string.get(entry_text[off], {}).get(
                'technique')
        text = entry_text[off]
        dst = translations.get(text)
        if dst is None:
            index_map[off] = off
            return off, None
        enc = P.encode_entry(dst)
        if len(enc) <= entry_alloc[off]:
            md_new[us_off + off:us_off + off + entry_alloc[off]] = \
                enc + b'\0' * (entry_alloc[off] - len(enc))
            index_map[off] = off
            inplace_ranges.append((us_off + off, us_off + off +
                                   entry_alloc[off]))
            t = 'in-place'
        else:
            index_map[off] = us_tail + len(appended)
            appended.extend(enc)
            t = 'appended'
        tech[t] += 1
        per_string[text] = dict(dst=dst, technique=t, old_offset=off,
                                new_offset=index_map[off],
                                alloc_old=entry_alloc[off],
                                need_new=len(enc),
                                extra=(text in extra_keys))
        return index_map[off], t

    cats = collections.Counter()
    por_metodo = collections.Counter()
    exemplos = collections.defaultdict(list)
    for s in sites:
        text = entry_text[s['old_idx']]
        if text in translations:
            new_off, t = planeja(s['old_idx'])
            repontado = new_off != s['old_idx']
            cat = ('traduzido_repointado' if repontado
                   else 'traduzido_inplace')
        elif text in frozen:
            cat = 'congelado'
        elif not is_cjk(text):
            cat = 'sem_cjk'
        else:
            cat = 'cjk_sem_tratamento'
        cats[cat] += 1
        if cat.startswith('traduzido'):
            por_metodo[s['meth']] += 1
        if len(exemplos[cat]) < 8:
            exemplos[cat].append('%s @il=%d %r' % (s['meth'], s['il'],
                                                   text[:40]))

    us_size_new = us_tail + len(appended)
    md_new.extend(appended)
    md_size_new = P.align8(len(md_new) + 64)
    md_new.extend(b'\0' * (md_size_new - len(md_new)))
    struct.pack_into('<I', md_new, pe.streams['#US']['rel'] + 4, us_size_new)

    # ---- auto-checagem do metadata copiado ------------------------------
    origem_md = bytes(buf[pe.md_off:pe.md_off + pe.md_size])
    ok_bytes = set(range(pe.streams['#US']['rel'] + 4,
                         pe.streams['#US']['rel'] + 8))
    for a, b in inplace_ranges:
        ok_bytes.update(range(a, b))
    md_fora = [i for i in range(pe.md_size)
               if md_new[i] != origem_md[i] and i not in ok_bytes]
    if md_fora:
        raise AssertionError('copia do metadata alterou byte nao previsto: %r'
                             % md_fora[:5])

    # ---- reaponta os operandos dos sites --------------------------------
    regioes = []          # (start, end, motivo)
    repontados = 0
    for s in sites:
        raw_tok = struct.unpack_from('<I', buf, s['op_off'])[0]
        if (raw_tok & 0xFFFFFF) != s['old_idx']:
            raise AssertionError('operando divergente em %#x' % s['op_off'])
        if entry_text[s['old_idx']] not in translations:
            continue
        new_off = index_map[s['old_idx']]
        if new_off == s['old_idx']:
            continue
        struct.pack_into('<I', buf, s['op_off'],
                         (raw_tok & 0xFF000000) | (new_off & 0xFFFFFF))
        regioes.append((s['op_off'], s['op_off'] + 4, 'ldstr'))
        repontados += 1

    # ---- metadata novo vai para o fim da .reloc -------------------------
    rel = pe.section('.reloc')
    md_new_file = rel['pr'] + 0x200
    md_new_rva = rel['va'] + 0x200
    vs = 0x200 + md_size_new
    sr = (vs + 0x1FF) & ~0x1FF
    out = bytearray(buf)
    if len(out) < md_new_file:
        out.extend(b'\0' * (md_new_file - len(out)))
    if len(out) < md_new_file + md_size_new:
        out.extend(b'\0' * (md_new_file + md_size_new - len(out)))
    out[md_new_file:md_new_file + md_size_new] = md_new
    if len(out) < rel['pr'] + sr:
        out.extend(b'\0' * (rel['pr'] + sr - len(out)))
    struct.pack_into('<I', out, rel['hdr'] + 8, vs)
    struct.pack_into('<I', out, rel['hdr'] + 16, sr)
    struct.pack_into('<I', out, rel['hdr'] + 36, 0x40000040)
    soi = (rel['va'] + max(vs, sr) + 0x1FFF) & ~0x1FFF
    struct.pack_into('<I', out, pe.opt_off + 56, soi)
    struct.pack_into('<II', out, pe.cli_off + 8, md_new_rva, md_size_new)
    regioes += [(rel['hdr'] + 8, rel['hdr'] + 12, '.reloc.VirtualSize'),
                (rel['hdr'] + 16, rel['hdr'] + 20, '.reloc.SizeOfRawData'),
                (rel['hdr'] + 36, rel['hdr'] + 40, '.reloc.Characteristics'),
                (pe.opt_off + 56, pe.opt_off + 60, 'SizeOfImage'),
                (pe.cli_off + 8, pe.cli_off + 16, 'CLI.MetaData dir')]

    # ---- bytes alterados dentro do arquivo original ----------------------
    permitido = set()
    for a, b, _ in regioes:
        permitido.update(range(a, b))
    fora_previsto = [i for i in range(min(len(orig), len(out)))
                     if orig[i] != out[i] and i not in permitido]

    with open(out_path, 'wb') as f:
        f.write(bytes(out))

    report = {
        'in': in_path, 'out': out_path,
        'md5_in': hashlib.md5(orig).hexdigest().upper(),
        'md5_out': hashlib.md5(bytes(out)).hexdigest().upper(),
        'us': dict(off=us_off, size_old=us_size, size_new=us_size_new,
                   tail=us_tail, appended_bytes=len(appended)),
        'metadata': dict(rva_old=pe.md_rva, rva_new=md_new_rva,
                         size_old=pe.md_size, size_new=md_size_new,
                         file_old=pe.md_off, file_new=md_new_file,
                         section='.reloc'),
        'reloc': dict(va=rel['va'], pr=rel['pr'], vs=vs, sr=sr,
                      size_of_image=soi, file_size=len(out)),
        'typedefs': len(pe.penet.net.mdtables.TypeDef.rows),
        'methoddefs': len(pe.penet.net.mdtables.MethodDef.rows),
        'corpos_parseados': len({(getattr(r, 'Rva', 0) or 0)
                                 for r in pe.penet.net.mdtables.MethodDef.rows
                                 if getattr(r, 'Rva', 0)}),
        'falhas_parse': falhas,
        'us_entries': len(entries),
        'sites_total': len(sites),
        'sites_por_categoria': dict(cats),
        'sites_repointados': repontados,
        'sites_ja_ok_inplace': cats['traduzido_inplace'],
        'sites_deixados_congelados': cats['congelado'],
        'sites_sem_cjk': cats['sem_cjk'],
        'sites_cjk_sem_tratamento': cats['cjk_sem_tratamento'],
        'sites_traduzidos_por_metodo': dict(por_metodo),
        'exemplos': {k: v for k, v in exemplos.items()},
        'entradas_traduzidas': len(per_string),
        'tecnicas': dict(tech),
        'entradas_extra_v2': sorted(k for k in per_string
                                    if per_string[k]['extra']),
        'enum_raw': dict(so_raw_apenas=sorted(so_raw)[:20],
                         so_dncil_apenas=sorted(so_dncil)[:20],
                         n_raw=len(set_raw), n_dncil=len(set_dncil)),
        'bytes_fora_das_regioes_previstas': len(fora_previsto),
        'bytes_fora_exemplos': fora_previsto[:10],
        'strings': per_string,
    }
    if report_path:
        json.dump(report, open(report_path, 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=1)
    return report


# --------------------------------------------------------------- verify
def resolve_installed(path, translations):
    """Enumerar os ldstr do DLL PATCHADO, resolver o texto e classificar."""
    b = open(path, 'rb').read()
    pe = P.PE(b)
    pe.penet = dnfile.dnPE(path)
    us = pe.penet.net.user_strings
    sites, falhas = enum_dncil(pe, b)
    cats = collections.Counter()
    cjk_com_traducao = []
    cjk_sem_tratamento = []
    for s in sites:
        tok = struct.unpack_from('<I', b, s['op_off'])[0]
        idx = tok & 0xFFFFFF
        try:
            txt = us.get(idx).value
        except Exception as e:
            txt = '<erro %s>' % e
        if is_cjk(txt):
            cats['cjk'] += 1
            cjk_com_traducao.append((s['meth'], s['il'], idx, txt[:30]))
        else:
            cats['nao_cjk'] += 1
    return dict(sites_total=len(sites), falhas=falhas, cats=dict(cats),
                cjk_com_traducao=cjk_com_traducao,
                cjk_sem_tratamento=cjk_sem_tratamento, buf=b, pe=pe)


def verify(orig_path, new_path, translations, frozen):
    b_orig = open(orig_path, 'rb').read()
    peo = P.PE(b_orig)
    peo.penet = dnfile.dnPE(orig_path)
    sites, falhas = enum_dncil(peo, b_orig)
    b_new = open(new_path, 'rb').read()
    pen = P.PE(b_new)
    pen.penet = dnfile.dnPE(new_path)
    usn = pen.penet.net.user_strings
    ok, bad, congelados = 0, [], 0
    for s in sites:
        src = peo.penet.net.user_strings.get(s['old_idx']).value
        exp = translations.get(src, src)
        idx = struct.unpack_from('<I', b_new, s['op_off'])[0] & 0xFFFFFF
        try:
            got = usn.get(idx).value
        except Exception as e:
            got = '<erro %s>' % e
        if got == exp:
            ok += 1
            if src in frozen:
                congelados += 1
        else:
            bad.append((s['meth'], s['il'], src[:30], exp[:30], got[:30]))
    to = len(peo.penet.net.mdtables.TypeDef.rows)
    mo = len(peo.penet.net.mdtables.MethodDef.rows)
    tn = len(pen.penet.net.mdtables.TypeDef.rows)
    mn = len(pen.penet.net.mdtables.MethodDef.rows)
    print('RESOLVE OK %d / ERRADO %d  (dos quais congelados: %d)'
          % (ok, len(bad), congelados))
    print('tabelas: TypeDef %d/%d  MethodDef %d/%d  (orig/novo)'
          % (to, tn, mo, mn))
    for x in bad[:10]:
        print('   ERRADO:', x)
    return 0 if (not bad and (to, mo) == (tn, mn)) else 1


def main():
    ap = argparse.ArgumentParser(description='patch v2 do heap #US')
    ap.add_argument('--in', dest='inp', default=DEF_ORIG)
    ap.add_argument('--out', dest='out')
    ap.add_argument('--report')
    ap.add_argument('--translations', default=DEF_TR)
    ap.add_argument('--extra', default=DEF_EXTRA)
    ap.add_argument('--frozen', default=DEF_FROZEN)
    ap.add_argument('--verify', metavar='PATCHED')
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args()
    tr, extra, frozen, _base = load_dicts(a.translations, a.extra, a.frozen)
    if a.verify:
        return verify(a.inp, a.verify, tr, frozen)
    if a.selftest:
        import tempfile
        tmp = tempfile.mkdtemp(prefix='dllv2_')
        r1 = patch_v2(a.inp, os.path.join(tmp, 'a.dll'), tr, frozen, extra)
        r2 = patch_v2(a.inp, os.path.join(tmp, 'b.dll'), tr, frozen, extra)
        print('idempotencia: md5 a=%s b=%s  -> %s'
              % (r1['md5_out'][:12], r2['md5_out'][:12],
                 'IGUAL' if r1['md5_out'] == r2['md5_out'] else 'DIFERENTE'))
        try:
            patch_v2(os.path.join(tmp, 'a.dll'), os.path.join(tmp, 'c.dll'),
                     tr, frozen, extra)
            print('guarda de re-patch: FALHOU (aceitou arquivo ja patchado)')
            return 1
        except SystemExit as e:
            print('guarda de re-patch: OK (%s)' % str(e)[:60])
        print('bytes fora das regioes previstas: %d'
              % r1['bytes_fora_das_regioes_previstas'])
        print('sites: total=%d repointados=%d inplace=%d congelados=%d '
              'sem_cjk=%d cjk_sem_tratamento=%d'
              % (r1['sites_total'], r1['sites_repointados'],
                 r1['sites_ja_ok_inplace'], r1['sites_deixados_congelados'],
                 r1['sites_sem_cjk'], r1['sites_cjk_sem_tratamento']))
        return 0
    if not a.out:
        ap.error('--out e obrigatorio')
    rep = patch_v2(a.inp, a.out, tr, frozen, extra, a.report)
    print('metadata: rva %#x -> %#x  size %d -> %d  (file %#x -> %#x, .reloc)'
          % (rep['metadata']['rva_old'], rep['metadata']['rva_new'],
             rep['metadata']['size_old'], rep['metadata']['size_new'],
             rep['metadata']['file_old'], rep['metadata']['file_new']))
    print('#US: off %#x  size %d -> %d  (+%d bytes)'
          % (rep['us']['off'], rep['us']['size_old'], rep['us']['size_new'],
             rep['us']['appended_bytes']))
    print('sites: total=%d  repointados=%d  inplace=%d  congelados=%d  '
          'sem_cjk=%d  cjk_sem_tratamento=%d'
          % (rep['sites_total'], rep['sites_repointados'],
             rep['sites_ja_ok_inplace'], rep['sites_deixados_congelados'],
             rep['sites_sem_cjk'], rep['sites_cjk_sem_tratamento']))
    print('tecnicas: %s' % rep['tecnicas'])
    print('bytes fora das regioes previstas: %d'
          % rep['bytes_fora_das_regioes_previstas'])
    print('md5 out: %s' % rep['md5_out'])
    return 0 if rep['bytes_fora_das_regioes_previstas'] == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
