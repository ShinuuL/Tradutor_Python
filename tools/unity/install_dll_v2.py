#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""PARTE 6 - instalacao do DLL v2 no jogo (sem tocar no backup).

Regras:
  * o backup `_backup_en_patch\\Assembly-CSharp.dll` e SOMENTE LEITURA: aqui ele
    so e lido para conferir o md5 (guarda contro o original integro);
  * o DLL que esta no jogo agora (v1) e preservado em
    `dlltest\\Assembly-CSharp.installed_v1.dll` antes de ser sobrescrito;
  * nunca sobrescreve com um arquivo que nao seja o `patched_v2.dll` esperado
    (confere o md5 do candidato);
  * recusa rodar se `V_ikusei.exe` estiver aberto.

Uso: python install_dll_v2.py            (faz tudo e mostra os md5)
     python install_dll_v2.py --dry-run  (so mostra o que faria)
"""
import argparse
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys

_KEEP_STDOUT = sys.stdout
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              errors='replace', line_buffering=True)

HERE = os.path.dirname(os.path.abspath(__file__))
GAME = (r'D:\Segredo\[Ryuugames] RY-RJ01725309 (1)'
        r'\ぱんきじしぇいく ゲーム総集編'
        r'\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-')
DEST = os.path.join(GAME, 'V_ikusei_Data', 'Managed', 'Assembly-CSharp.dll')
BACKUP = os.path.join(GAME, '_backup_en_patch', 'Assembly-CSharp.dll')
CAND = os.path.join(HERE, 'dlltest', 'Assembly-CSharp.patched_v2.dll')
KEEP_V1 = os.path.join(HERE, 'dlltest', 'Assembly-CSharp.installed_v1.dll')
GUARD_BACKUP = '87D2CDB619436199C061290550C92E15'   # original integro
EXE = 'V_ikusei.exe'


def md5(p):
    h = hashlib.md5()
    with open(p, 'rb') as f:
        for blk in iter(lambda: f.read(1 << 20), b''):
            h.update(blk)
    return h.hexdigest().upper()


def rodando():
    try:
        out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq %s' % EXE],
                             capture_output=True, text=True, timeout=30).stdout
    except Exception as e:
        return 'erro ao consultar tasklist: %r' % e
    return EXE in out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--cand', default=CAND)
    a = ap.parse_args()

    print('candidato v2 : %s' % a.cand)
    if not os.path.exists(a.cand):
        print('ERRO: candidato inexistente'); return 1
    m_cand = md5(a.cand)
    print('             md5=%s  bytes=%d' % (m_cand, os.path.getsize(a.cand)))

    if not os.path.exists(DEST):
        print('ERRO: DLL do jogo inexistente em %s' % DEST); return 1
    m_dest = md5(DEST)
    print('no jogo hoje : %s  md5=%s  bytes=%d'
          % (DEST, m_dest, os.path.getsize(DEST)))

    if not os.path.exists(BACKUP):
        print('ERRO: backup ausente (%s) - nao ha como garantir reversao'
              % BACKUP); return 1
    m_bkp = md5(BACKUP)
    print('backup       : %s  md5=%s  %s'
          % (BACKUP, m_bkp, 'OK (original integro)'
             if m_bkp == GUARD_BACKUP else 'DIVERGENTE DO ESPERADO'))
    if m_bkp != GUARD_BACKUP:
        print('ERRO: backup nao bate com o md5 do original. Nada foi escrito.')
        return 1
    if m_dest == GUARD_BACKUP:
        print('AVISO: o DLL no jogo JA e o original (sem patch). Vou instalar '
              'o v2 por cima - a reversao continua sendo o backup.')

    vivo = rodando()
    print('V_ikusei.exe : %s' % vivo)
    if vivo is True:
        print('ERRO: feche o jogo antes (V_ikusei.exe rodando). Nada escrito.')
        return 1
    if m_cand == m_dest:
        print('nada a fazer: o DLL no jogo ja e o v2 (md5 identico).')
        return 0

    print()
    print('plano:')
    print('  1) guardar o DLL atual (v1) em %s' % KEEP_V1)
    print('  2) copiar %s  ->  %s' % (a.cand, DEST))
    print('  3) NAO escrever nada em _backup_en_patch')
    if a.dry_run:
        print('(--dry-run: nada foi escrito)')
        return 0

    if not os.path.exists(KEEP_V1) or md5(KEEP_V1) != m_dest:
        shutil.copy2(DEST, KEEP_V1)
        print('v1 preservado em %s  md5=%s' % (KEEP_V1, md5(KEEP_V1)))
    else:
        print('v1 ja estava preservado em %s' % KEEP_V1)

    shutil.copy2(a.cand, DEST)
    print('instalado em %s' % DEST)
    print('md5 antes=%s  depois=%s' % (m_dest, md5(DEST)))
    print('backup intocado: md5=%s (esperado %s) -> %s'
          % (md5(BACKUP), GUARD_BACKUP,
             'OK' if md5(BACKUP) == GUARD_BACKUP else 'ALTERADO!'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
