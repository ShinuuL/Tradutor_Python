# Reverter as texturas (install_tex)

Estado instalado em 20/10/2026: **54 texturas** em `resources.assets` e `sharedassets0.assets`.

## Reversão

Com o jogo **fechado**, rode:

```
cd C:\Users\kinga\AppData\Local\Temp\opencode\gtrans
python -c "import json,os;bk=r\'C:\Users\kinga\AppData\Local\Temp\opencode\gtrans\texbackup\';g=r\'D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-\V_ikusei_Data\';[ (lambda r: (lambda f: (f.seek(r[\'offset\']), f.write(open(os.path.join(bk,r[\'blob\']),\'rb\').read()), f.close()))(open(os.path.join(g,r[\'file\']),\'r+b\')))(r) for r in json.load(open(os.path.join(bk,\'originals.json\'),encoding=\'utf-8\')) ]"
```

Ou, equivalente e mais seguro, restaure as cópias completas:

```
copy /Y texbackup\resources.assets.pre   \"<JOGO>\V_ikusei_Data\resources.assets\"
copy /Y texbackup\sharedassets0.assets.pre \"<JOGO>\V_ikusei_Data\sharedassets0.assets\"
```

## md5

- `resources.assets`  antes=`690559A6F5CA0969F302A983E02F3620`  depois=`F411AE1DB6D8DEC775FDAD3F96477461`  bytes=161160536
- `sharedassets0.assets`  antes=`B89C15C3F1C85BECEBB8388C807F8E3F`  depois=`E07639A25A951EE138D1E72CC0E12A3A`  bytes=38932448

## Regiões

Cada textura tem `offset` e `length` em `texbackup/originals.json`, com o blob original em `texbackup/blobs/<key>.bin`.

## Não revertido por este script

- `Assembly-CSharp.dll` (patch de texto) — ver `REVERT_DLL.md`.
- 6 texturas DXT1 (ver abaixo).

## Pendências conhecidas

