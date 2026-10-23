# Estado final — tradução EN do jogo (V_ikusei)

## Resultado

Jogo jogável em inglês nas camadas de texto:

| camada | onde | estado |
|---|---|---|
| diálogo/cenários | 5 CSVs + TextAssets | traduzido |
| literais de UI da DLL | `Assembly-CSharp.dll` (heap `#US`) | 1333 sites, 0 CJK sem tratamento |
| `displayName` de itens/ações | `resources.assets` / `level*` | 208 strings, 440 trocas |
| texturas de UI com texto assado | 78 texturas | traduzidas e verificadas |

## Arquivos do jogo (md5 atuais)

| arquivo | bytes | md5 |
|---|---|---|
| `V_ikusei_Data\Managed\Assembly-CSharp.dll` | 1.209.856 | `BE8B1A8E85D064067BE220D791620FEF` |
| `V_ikusei_Data\resources.assets` | 161.160.536 | `5F0737249A03F41C352D278B99B412AE` |
| `V_ikusei_Data\resources.assets.resS` | 6.302.546.576 | `A212946CB1BFD7C5F305A7C7DC4AC9DF` |
| `V_ikusei_Data\sharedassets0.assets` | 38.932.448 | `FB459076A71E484263DD512797C16103` |
| `V_ikusei_Data\sharedassets2.assets` | 6.080.328 | `985C28A7118B3C62DBB6B4E9E5A7B384` |
| `V_ikusei_Data\sharedassets5.assets` | 42.480 | `0F7BCBDB738D8133430EBF41C7F26EA0` |
| `V_ikusei_Data\level2` | 478.192 | `61E750D56920D34FCB8F0F4A7DE83828` |
| `V_ikusei_Data\level4` | 1.911.760 | `FCEEAE712D3667382326000EDA2A42B9` |
| `_backup_en_patch\Assembly-CSharp.dll` (original) | 753.664 | `87D2CDB619436199C061290550C92E15` |

## Texturas

- **78 no total**: 54 do primeiro lote (48 RGBA32 pixel-exato + 6 DXT1), 4 abas de menu,
  2 painéis de configuração, 7 cards de live, 1 mapa, 6 telas de tutorial (3 SNS + 3 live),
  4 rótulos de HUD do minigame.
- RGBA32 inline (`install_list.py`): grava bloco de tamanho fixo no offset localizado.
- DXT1 (`install_dxt1.py`): reencode BC1 **só dos blocos alterados** (2–11% do total).
- Streamed (`resources.assets.resS`, ex.: card 296): escrita por offset absoluto no `.resS`.
- Reversão: PNGs `_before` em `texstage/preview/` (lossless) + `texbackup/`.

## Gates executados

- `install_list.py --verify`: 13/13 (`decoded=True raw=True`).
- `install_dxt1.py --verify`: 12/13 OK + 1 `SUSPEITO` por `maxerr` 62 (só quantização de texto:
  1.164 px de 2,36 M, maior cluster 55 px, `meanerr` 0,25).
- `install_tabs.py --verify`: 4/4; `check_tabs.py`: 0 byte divergente fora das regiões previstas.
- `patch_dll_v2.py --verify`: RESOLVE 1333 OK / 0 errado.
- `gate_v2.py`: **GATE PASS** (`sites_CJK_com_traducao_disponivel=0`,
  `sites_CJK_sem_tratamento=0`, tabelas idênticas ao original).
- `dn_gate.py`: OK (440 trocas, 5 arquivos).
- Nenhum `.assets` mudou de tamanho; contagem/tipo de objetos preservada.

## Fora de escopo (decisão registrada)

- Logo/título do jogo (`ロゴ`, `sharedassets0.assets:24`) — arte, não texto de UI.
- Logo de nome em kana `p41 S文字` (ださぴつ).
- **Mockups de design** (duplicam UI que existe como peças separadas já traduzidas):
  `設定画面` (223, 244), `全体` (241, 271), `ミニゲーム` (266), `UI配置確認用` (63),
  `フレーム配置確認` (152), `map下書き` (334) e afins.
- Carimbo `雑談` dentro das telas de tutorial (é o "título" da capa de exemplo, não UI).
- Cabeçalho do minigame **assado nas telas de tutorial** (`スコア/コンボ/正解/ミス/BEST`):
  é japonês e duplica o HUD real (esse sim traduzido nas texturas 240/285/301/308).
- Comentários fictícios e balões de fala dentro das telas de tutorial (japonês).

## Limitações conhecidas

- Texto redesenhado não tem o traço exato do original; nos tutoriais usa-se a fonte gótica
  (YuGothB) sobre fundo reconstruído por blur, e a fonte manuscrita (Segoe Print Bold) nos
  rótulos de UI/HUD.
- DXT1 reencodado perde detalhe dentro da área do texto (erro médio < 0,3).
- Inconsistência herdada do patch original: descrições dizem **Toy Shop**, a textura da loja
  diz **Adult Shop** (mantida como estava instalada).
