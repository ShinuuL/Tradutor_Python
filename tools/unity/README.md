# tools/unity — ferramentas da sessão Unity (extraídas para o repo)

Estes scripts **não são um pacote**. São o ferramental real que traduziu um jogo Unity
comercial (build Windows, pasta `V_ikusei_Data`) e que hoje vive versionado aqui para não
morrer junto com o `%TEMP%`.

- **O que ler primeiro**: `docs/PLAYBOOK_TRADUCAO_UNITY.md` (o método) e
  `docs/CONTINUIDADE_E_ARMADILHAS.md` §7 (sintoma → causa → regra).
- **Estado**: funcionaram no jogo citado. Não têm testes, não têm CLI uniforme, não têm
  tipagem. Foram escritos para resolver o problema, não para durar.
- **Não importe daqui** em `src/tradutordgames/` sem uma fase aprovada (P4 do plano).
  O caminho de promoção é reescrever com teste, não copiar.

## Antes de rodar em qualquer jogo

Todo script tem caminhos absolutos no topo. Troque **as quatro constantes**:

```python
GAME = r"D:\...\<pasta do jogo>"            # raiz do jogo
DATA = os.path.join(GAME, "V_ikusei_Data")  # pasta com .assets  (nome varia por build)
WT   = r"C:\...\gtrans"                     # pasta de trabalho (dumps, staging, backups)
```

Além disso, vários scripts leem JSON de entrada pelo nome (`tex_all.json`,
`tex_inventory.json`, `dn_src.json`, `dll_translations.json`…). Esses arquivos estão em
`_data_exemplo/` como **modelo de formato** — copie para o `WT` do jogo novo e regenere com
o seu jogo, não reaproveite os valores.

## Layout das pastas

| pasta | o que tem |
|---|---|
| `extracao/` | inventário de strings do jogo e da DLL |
| `inspecao/` | dump/visualização de texturas, triagem UI×ilustração, sonda de uso, régua |
| `instalacao/` | instaladores de textura (RGBA32, DXT1, abas) e gates byte-a-byte |
| `dll/` | patch de strings `#US` na DLL + instalação + gate |
| `displayname/` | pipeline `displayName`/typetree (prep → validate → overrides → patch → gate) |
| `texturas/` | construtores de textura (UI, cards, mapa, tutorial, HUD) |
| `texto/` | patch de arquivos de texto (CSV etc.) |
| `_data_exemplo/` | JSON da sessão real, como modelo de formato |

**Imports entre scripts são por pasta**: `texturas/texbuild.py` importa `texspec`/`texjobs`
(mesma pasta) e `dll/patch_dll_v2.py`/`dll/gate_v2.py` importam `patch_dll` (idem — módulo
hoje ausente do repo, ver CONTINUIDADE). Rode cada script **de dentro da sua pasta** ou com
o caminho completo; não mova um script para fora do seu grupo.

## Ordem de uso (comandos a partir de `tools/unity/`)

| etapa | script | comando (PowerShell e `py -3.14`) |
|---|---|---|
| inventário de strings | `extracao/extract_strings.py` | `py -3.14 extracao\extract_strings.py` → `strings_master.jsonl` |
| strings da DLL | `extracao/dll_strings.py` | `py -3.14 extracao\dll_strings.py` |
| ver uma textura | `inspecao/dump_pid.py` | `py -3.14 inspecao\dump_pid.py resources.assets 27 213` |
| estado atual (o que já foi patchado) | `inspecao/cur_dump.py` | `py -3.14 inspecao\cur_dump.py 213 300` → `_scan_cur\cur_<pid>.png` |
| contact sheet em lote | `inspecao/cur_sheets.py` | `py -3.14 inspecao\cur_sheets.py` |
| UI vs ilustração | `inspecao/triagem_tex.py` | `py -3.14 inspecao\triagem_tex.py` |
| textura ← Sprite | `inspecao/ref_tex.py` | `py -3.14 inspecao\ref_tex.py` → `texstage\referencias.json` |
| sonda de uso (órfã = mockup?) | `inspecao/usage_scan.py` | `py -3.14 inspecao\usage_scan.py 27 213` (heurística: **não** é prova sozinha, ver playbook §6.1) |
| recorte com régua | `inspecao/grid_crop.py` | `py -3.14 inspecao\grid_crop.py "_scan_cur\cur_213.png" x0 y0 x1 y1 3 25` |
| instalar RGBA32 / streamed | `instalacao/install_list.py` | `py -3.14 instalacao\install_list.py --check resources.assets:27` → `--apply` → `--verify` |
| instalar DXT1/BC1 | `instalacao/install_dxt1.py` | edite `ALVOS`, `py -3.14 instalacao\install_dxt1.py --apply`, `--verify` |
| instalar abas (lote fixo) | `instalacao/install_tabs.py` | `--check` / `--apply` / `--verify` |
| gate byte-a-byte | `instalacao/check_install2.py`, `instalacao/check_tabs.py`, `instalacao/check_tabs_area.py` | conferem que só as regiões previstas mudaram |
| patch da DLL (`#US`) | `dll/patch_dll_v2.py` + `dll/install_dll_v2.py` + `dll/gate_v2.py` | ver `--help` (argparse) |
| `displayName`/typetree | `displayname/dn_prep.py` → `dn_validate.py` → `dn_overrides.py` → `patch_dn.py` → `dn_gate.py` | `patch_dn.py --check` / `--apply` |
| arquivos de texto (CSV etc.) | `texto/apply_patch.py` | `--src <originais> --out <destino> --backup <bak> [--gamesrc <raiz>]` |

## Construtores de textura (`texturas/` — o que sobrou de cada caso)

| script | cobre |
|---|---|
| `texbuild.py` + `texspec.py` + `texjobs.py` | lote das 54 texturas de UI: estilos `white_marker` / `marker`, fundo `rect` / `interp` / `blur`, máscara passa-alta |
| `cards_build.py` + `card_probe.py` | cards de live (apagar CJK, redesenhar em inglês, glow ciano) |
| `map_build.py` | placas do mapa (máscara por cor, texto girado) |
| `tut_build.py` | telas de tutorial (blocos de parágrafo, `bg='auto'`) |
| `hud_build.py` | rótulos só-texto do HUD (canvas transparente + branco) |

Os `.py` são **exemplos executáveis de técnica**, não biblioteca: a lógica reutilizável
(máscara, apagar, medir bbox, auto-fit, encode BC1) é o que deve virar código de produção
na P4.

## Limites conhecidos (leia antes de confiar)

- `usage_scan.py` conta ocorrências dos bytes do `path_id`: **todo** sprite tem ~1 hit por
  arquivo, então "0 ocorrências" descarta mockup, mas ">0" não prova que aparece em jogo.
- `install_dxt1.py` regrava `dxt1_offsets.json` só com o que está em `ALVOS`: **acrescente**
  ao dicionário, nunca substitua (senão você perde o histórico de offsets).
- `install_list.py` valida `decoded` e `raw`; para textura em `.resS`, leia a imagem do
  `.assets` e o bloco cru em `registro["arquivo"] + registro["abs_offset"]`.
- Nenhum script faz backup automático de `.assets` inteiro — só de região/bloco. O backup
  completo (`_backup_en_patch\`, `texbackup\`) foi feito uma vez, à mão.
- Nada aqui usa `wrangler`/rede: são ferramentas locais de asset.

## Dados de exemplo

`_data_exemplo/` (250 KB) guarda os JSON de entrada/saída da sessão real:

| arquivo | o que mostra |
|---|---|
| `tex_all.json`, `tex_inventory.json`, `referencias.json` | inventário de texturas e quem referencia cada uma |
| `install_registry.json`, `dxt1_offsets.json` | **offsets instalados** (necessário para reverificar sem redescobrir) |
| `dll_translations.json`, `dll_v5_extra.py` | formato do input do `patch_dll_v2.py` |
| `dn_src.json`, `dn_strings.json`, `dn_en_final.json` | formato do input do `patch_dn.py` (208 strings) |

`docs/exemplo-unity/` tem o relatório final daquela tradução (`ESTADO_FINAL.md`) e os dois
procedimentos de reversão (`REVERT_TEX.md`, `REVERT_DLL.md`).
