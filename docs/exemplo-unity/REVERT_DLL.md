# Reverter o patch de tradução do `Assembly-CSharp.dll`

## O que foi alterado

| item | valor |
| --- | --- |
| arquivo | `<JOGO>\V_ikusei_Data\Managed\Assembly-CSharp.dll` |
| original | 753.664 bytes — md5 `87D2CDB619436199C061290550C92E15` |
| patchado (instalado) | 1.208.320 bytes — md5 `BA1CB304459B1B4AADF309C5A031D41A` |
| backup do original | `<JOGO>\_backup_en_patch\Assembly-CSharp.dll` (md5 `87D2CD…2E15`) |
| registro | `<JOGO>\_backup_en_patch\backup_manifest.json` → entrada `Assembly-CSharp.dll` |

`<JOGO>` = `D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-`

Nenhum outro arquivo de `V_ikusei_Data` foi tocado por este patch (os assets são de
outro agente). O `backup_manifest.json` ganhou **uma** entrada nova (a do DLL) e os
campos `count`/`backup_ok` passaram de 13 para 14; as 13 entradas de assets não foram
alteradas.

## Como reverter

O caminho tem colchetes (`[Ryuugames]`), então use `-LiteralPath`:

```powershell
$jogo = "D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-"
Copy-Item -LiteralPath "$jogo\_backup_en_patch\Assembly-CSharp.dll" -Destination "$jogo\V_ikusei_Data\Managed\Assembly-CSharp.dll" -Force
(Get-FileHash -LiteralPath "$jogo\V_ikusei_Data\Managed\Assembly-CSharp.dll" -Algorithm MD5).Hash
```

O hash final tem de ser `87D2CDB619436199C061290550C92E15`.

Não há nada mais a desfazer: o patch não criou arquivos dentro do jogo e não
mexeu em nenhum outro DLL/asset. O jogo deve estar **fechado** durante a cópia
(o Windows mantém o arquivo travado com o processo aberto).

## O que o patch faz (resumo técnico)

Patch do **heap `#US`** do metadata .NET: as 230 strings de UI/display ganham a
versão em inglês e os operandos `ldstr` correspondentes são reapontados.

- 926 entradas no `#US` estão **empacotadas** (sem padding) e o `#Blob` está
  84242/84244 cheio, ou seja **não há espaço livre** dentro do metadata. Como
  227 das 230 traduções são maiores que a string original, o metadata precisou
  crescer 9.237 bytes.
- O crescimento foi feito **copiando o metadata inteiro** (445.316 bytes) para
  dentro da seção `.reloc` (última seção, VA `0xBC000`, offset cru `0xB7E00`, que
  terminava exatamente no EOF). O `CLI header` passou a apontar para a cópia
  (`MetaData.Rva 0x4CA28 → 0xBC200`), o `#US` da cópia recebeu as 227 entradas
  novas logo depois do fim do `#Blob` e `#US.Size` cresceu de 38.584 para
  132.081. Na `.reloc` só mudaram `Misc.VirtualSize`, `SizeOfRawData` e a flag
  `MEM_DISCARDABLE` (removida), além de `SizeOfImage` (`0xBE000 → 0x12C000`).
- 3 strings couberam **in-place** (`{0}要使用吗？`, `前往`, `{0:F1}秒`): foram
  reescritas no mesmo offset, resto da alocação zerado.
- Só 289 operandos `ldstr` mudaram (as 227 entradas novas têm 289 referências).
  O byte alto do token (`0x70…`) é preservado. O metadata original dentro do
  `.text` ficou intacto (espaço morto).
- Placeholders .NET (`{0}`, `{0:D2}`, `{2:N0}`, `{0:#,0}`, `{0:0.##}`,
  `{0:F1}`), tags rich text e `\n` foram preservados; nada de CJK no destino.
  Literais `log`/`id` (197) foram congelados de propósito (ver
  `dll_frozen.json`).

## Arquivos do patch (pasta de trabalho)

`C:\Users\kinga\AppData\Local\Temp\opencode\gtrans\`

- `patch_dll.py` — aplica o patch (`--in/--out/--report`, `--verify`)
- `install_dll.py` — backup + instalação
- `dll_translations.json` (230 entradas), `dll_frozen.json` (197 congeladas),
  `dll_lit_classes.json` (427 literais, `log 188 / display 230 / id 9`)
- `dlltest\patch_report.json` — relatório por string (técnica, offsets)
- `dlltest\Assembly-CSharp.orig.dll` / `Assembly-CSharp.patched.dll`
