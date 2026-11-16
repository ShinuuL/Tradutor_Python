# Progresso — Digimon Story: Sunburst (NDS) → PT-BR

Status: **PARADO** a pedido do dev (16/11/2026).

## O que está pronto e validado

### Pipeline de tradução (aprovado pelo dev em `src/`)
- `llm_engine.py`, `prompt.build_system_prompt`, `adapters/nds_llm.py`, `tests/test_nds_llm.py`.
- `extend_font` / `_check_accent_slots` / `require_base` em `nds_write.py` (estende `font_dg` com slots de acento 0x13C..0x155).
- `build_rom` com `menu_font_path`.
- Glossário: `docs/glossary_sunburst.txt` (Digipendant, DemiDramon, Highlight Heaven, Dark Center, AirDramon, Hououmon, Tamer, Farm, informal, sem apóstrofo). `docs/glossary.txt` é de OUTRO projeto — ignorar.

### Gates (última medição)
- `check`: exit 0 — **7127 aprovadas, 92 puladas, 0 erros**.
- `build`: exit 0 → `build/nds_sunburst_ptbr.nds`.
- `pytest -q`: **650 passed, 8 skipped, 1 xfailed**.

### Tradução em si
- Feito: menu principal, Wi-Fi, ajuda (g22/g24), maior parte das 7127 strings.
- Não feito: tela de nome, strings pós-gênero, mensagens de save/gênero no ARM9 (patch in-place próprio, fora do MSG.PAK), logo katakana (paleta NCLR não confiável).
- BPS desatualizado: `build/Digimon-Story-Sunburst-PT-BR-Patch-v1.0.bps` ainda não tem as 7127 strings.

## Bug em investigação: acentos não renderizam no menu

### Sintoma
- `0x13C` (Á) renderiza como **bloco branco sólido** #FBFBFB (~8.8x12.8 game px, window 1538-1570 x 795-842).
- `0x14E` (ê) renderiza como **lacuna** (fundo do Agumon aparece).

### Prova conclusiva (bissect, 6 boots)
- **A rota do 0x13C é `font_b00[316]`** (offset `0x01FC4480`, stride 130, FAT de `dat/font/font_b00.ntt`).
  - Só-b00 → bloco some; só-órfã / só-font00 → bloco persiste; b00-zero → some; b00-adv8 → persiste.
  - `b00-copiaA` (cópia do glifo 'A' real da própria b00 para [316]) → **um 'A' de verdade apareceu** no menu. Logo o motor lê e desenha esse slot literalmente.
- `0x14E`=334 está fora do range de `font_b00` (count=320) e o FAT não tem folga (FAT=41608 = arquivo exato) → daí a lacuna.
- Descartados: fonte órfã em `0x01FCF000`, `font00`, offsets estáticos hdr=8 das strides 68/128/130/132 (letras A..J, nada mudou), arquivo `.ntp` (36 B), byte de advance (9→8 não muda nada). O que manda é o **bitmap**.

### Em aberto (não explicado)
- O bitmap original de `b00[316]` é um padrão de barras com values **0 e 3** (hist: 0→139, 3→117), mas renderiza como **bloco 100% sólido** (sem os buracos). O motor não o desenha literalmente. Hipóteses não testadas: paleta da b00 só enxerga 0-3, validação do motor, leitura com stride/hdr diferente.
- Medidas: bloco 33x48 window = 8.8x12.8 game; 'A' do copiaA = 19x30 window = 5.1x8.0 game; letra 'V' de Voltar = 39x34 window.

## Build atual NÃO serve para validar
- `build/nds_sunburst_ptbr.nds` está **contaminada pelos testes A/B** (slots 316/334 = 'A'/'B') e contém strings de teste no ptbr.

### Strings de teste a reverter em `translations/nds_sunburst/ptbr.jsonl`
- g64 i54: `'Novo jogo{BR}Continuar{BR}Ajustes Wi-Fi{BR}Voltar Áê'` → `'Novo jogo{BR}Continuar{BR}Ajustes Wi-Fi{BR}Voltar'`
- g64 i57: `'Escolha o gênero Á{BR}{BR}Menino  ê  Menina'` → `'Escolha o gênero{BR}{BR}Menino     Menina'`

### Comandos (cwd = raiz do projeto)
```
python -m tradutordgames.adapters.nds_translate check --rom "D:\Games\melonDS-1.1-windows-x86_64\Digimon Story - Sunburst (Japan) (Rev 1)\Digimon Story - Sunburst (Japan) (Rev 1).nds" --map translations/nds_sunburst/ptbr.jsonl
python -m tradutordgames.adapters.nds_translate build --rom "<rom acima>" --out build/nds_sunburst_ptbr.nds --map translations/nds_sunburst/ptbr.jsonl
pytest -q
```

## Regras operacionais (aprendidas)
- **NUNCA rodar `montar_mapa.py`** — sobrescreveu125 correções do `ptbr.jsonl` (untracked, sem git).
- Pipeline por lote: `por_jp/*.jsonl` → `consertar_lote.py` → `validar_lotes.py` → merge no ptbr → `check` → `build`.
- `consertar_check.py <check.txt>` substitui só as entradas que falham no check.
- ROM original em `D:\Games\melonDS-...` nunca é aberta para escrita.
- Navegação no melonDS: só `click x,y` (teclas inúteis); janela MAXIMIZADA (client 1920x1009); foco via truque `AttachThreadInput`; `mexer_por_clique.py --pid <pid> click 1240,420` sai com exit 2 se foco falhar.
- Boot de teste: matar melonDS → Start-Process com ROM de teste → sleep 14 → foco → click 1240,420 → sleep 3 → `capturar_melonds.py` → crop (1240,750)-(1660,890) resize 3x NEAREST.
- PowerShell: sem `&&`, sem `head`/`grep`; redirect sai UTF-16; preferir arquivos `.py`.
- Pesquisa: `%webfacht%` / context7; `websearch` pode falhar (HTTP 402), `webfetch` funciona.
- Não usar plugin HaIA neste projeto.

## Próximos passos ao retomar (ordem sugerida)
1. Reverter strings de teste no ptbr (g64 i54, g64 i57) e regenerar build limpa (sem contaminação A/B) → `check` + `build`.
2. Explicar o render sólido de `b00[316]` (testes `b00-zero` já feitos; faltam interpretar a paleta/validação) — planejado: `b00-FF` e análise de paleta.
3. Com a rota entendida, corrigir em `src/` (com aprovação do dev): gravar o glifo de acento onde o motor realmente lê (`font_b00[316]` / estender `font_b00` para o índice 334+), rebuild e revalidar no emulador.
4. Pedir `OPENROUTER_API_KEY`, rodar piloto do runner `nds_llm` no grupo g00 antes de escalar para as restantes `todo`.
5. Tratar strings de save/gênero no ARM9; regenerar BPS ao final.

## Arquivos-chave
- `src/tradutordgames/adapters/nds_write.py` — `extend_font`, `ACCENT_BASE_CODE=0x13C`, `NttFont`/`NttGlyph` (66 B), `repack_rom`.
- `src/tradutordgames/adapters/nds_translate.py` — `build_rom`, `check_translation`, CLI.
- `src/tradutordgames/adapters/nds.py` — `NdsRom`, FNT/FAT, `GLYPHS` (0x0..0xF5), `decode_codes`, `parse_msg_pak`.
- `translations/nds_sunburst/ptbr.jsonl` — **nunca rodar `montar_mapa.py`**.
- `reports/nds_sunburst/teste_rotas3.py` — bissect atual (modos: orfa, orfa-solida, fat, font00, b00b01, b00, b01, b00-zero, b00-adv8, b00-copiaA).
- `reports/nds_sunburst/teste_rotas.py` / `teste_rotas2.py` — rodadas 1 e 2.
- `reports/nds_sunburst/mexer_por_clique.py`, `capturar_melonds.py`, `melonds.pid`.
- `reports/nds_sunburst/shots/` — `rotas_r1.png` (bloco), `rotas3_b00copiaA*.png` (A real), `rotas3_b00zero*.png`, `rotas3_b00adv8*.png`, `bloco_mapa.txt`.
- `docs/investigation_nds_sunburst.md` — investigação anterior.

## Kanji tabela (referência)
`0x0113`=体, `0x011E`=火, `0x011F`=雷, `0x0121`=水, `0x0133`=上, `0x0137`=島/用, `0x0138`=光, `0x0139`=獣, `0x013A`=機, `0x012E/0x012F`=誕生.

## Regras do check
`tag_sequence` idêntica; `target_lines ≤ source_lines`; linhas ≤192px; sem `espaco sobrando`; glifos só de GLYPHS+ACCENTED+EXTRA; `？` fullwidth; sem `'` `"` `~` ASCII; linha vazia aceita em paridade com o original.
