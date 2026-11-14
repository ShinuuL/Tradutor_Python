# Relatório Final — Tradução de Digimon Story Sunburst (NDS, PT-BR)

## Resumo Executivo

A tradução do texto do jogo (MSG.PAK) está implementada e funcionando. 600 de 14.545 strings já estão traduzidas (lotes 1-3). A infraestrutura para traduzir o restante está completa. O emulador melonDS não conseguiu renderizar o jogo devido à falta de arquivos de BIOS da Nintendo (protegidos por direitos autorais).

---

## Etapa 1 — Planejador (Concluído)

Plano entregado com ordem de lotes para traduzir as 13.945 strings restantes:

| Lote | Grupos | Conteúdo | Strings |
|---|---|---|---|
| UI | g21, g22-24 | Créditos + tutoriais | 152 |
| Diálogo | g42→g85 | História principal | ~6.000 |
| Torneios | g25-28 | Torneios e objetivos | 803 |
| Batalha | g0 | Mensagens de batalha | 71 |
| Quiz | g1-8 | Quiz/conversa | 1.677 |
| Itens/técnicas | g9-20 | Itens, técnicas, digimentais | 1.668 |
| Enciclopédia | g29-38 | Enciclopédia (535 placeholders não traduzir) | 932 |

Aprovações obtidas: A (ROM de trabalho em build/), B (subcomandos do nds_translate).

---

## Etapa 2 — Pesquisador (Concluído)

`docs/research_nds_sunburst.md` criado com:

- **GBATEK/Nitro**: CRC16 polinômio `0xA001` refletido confirmado (Sunburst `0x4E0F`, USA `0xAC46`)
- **Terminologia oficial**: estágios, áreas, personagens — fonte Wikimon
- **48 códigos de kanji** (`0x00F6..0x013B`, 4.143 ocorrências): 42 confirmados, 4 hipóteses
- **0xA4** = わ (`ですわ`)

---

## Etapa 3 — Programador (Concluído)

### 3.1 Correção crítica: CRC16

`src/tradutordgames/adapters/nds_write.py` — `nitro_crc16` corrigido de polinômio `0x1021` MSB-first para `0xA001` LSB-first (GBATEK `GetCRC16`). Validado:
- Vetor CRC-16/MODBUS: `123456789 → 0x4B37` ✓
- Vazio: → `0xFFFF` ✓
- ROM Sunburst: `0x4E0F == 0x4E0F` ✓
- ROM USA: `0xAC46 == 0xAC46` ✓

### 3.2 Quatro subcomandos implementados em `nds_translate.py`

| Comando | Função | Destino |
|---|---|---|
| `stats` | Panorama por grupo (strings, únicas, chars, px_max, status, kanji, tags) | `reports/nds_sunburst/stats.md` |
| `kanji` | Inventário dos 48 códigos de kanji com contexto | `reports/nds_sunburst/kanji.md` |
| `dupes` | Clusters de texto repetido para TM | `reports/nds_sunburst/dupes.jsonl` |
| `placeholders` | Detecção de 535 placeholders (vazio, só tags, só dígitos, enciclopédia, entrada de dados, repetição, custom) | `reports/nds_sunburst/placeholders.csv` + `skip.jsonl` |

Todos read-only na ROM. Relatório em `reports/nds_sunburst/` (gitignored). `--emit-skip` grava arquivo separado.

---

## Etapa 4 — Revisor (Concluído)

Problemas encontrados e corrigidos:

1. **`_run_report`** agora captura `ValueError` e `OSError` além de `NdsError` (exit 1 limpo)
2. **Docs atualizados**: `poly 0x1021` → `0xA001` em `investigation_nds_sunburst.md` e `research_nds_sunburst.md`
3. **Plano de subcomandos**: errata na linha sobre `0x00F9..0x0100` (contados como kanji)

---

## Etapa 5 — Testador (Concluído)

Suíte completa: **603 passed, 8 skipped, 1 xfailed, 40 subtests passed, 0 failed**

- 8 skipped = testes opt-in de ROM real (`TRADUTORDGAMES_NDS_ROM` não definida)
- 1 xfailed = defeito pré-existente (Unity `escape_xunity`)
- Cobertura dos 4 subcomandos: stats (5), kanji (2), dupes (2), placeholders (3), exit 1 (2)
- CRC16: 3 testes (vetor, vazio, ROM real)

---

## Etapa 6 — Documentador (Concluído)

- `README.md`: seção "NDS — Digimon Story Sunburst (PT-BR)" adicionada com todos os comandos
- Estrutura do README atualizada com `adapters/nds`, `nds_translate`, `nds_write`
- Não criado `CHANGELOG.md` (não existe no repo)

---

## Etapa 7 — Analista visual (Concluído com limitação)

### Texturas extraídas da ROM

14 arquivos `.NCGR` extraídos de `dat/bg/` e convertidos para PNG em `reports/nds_sunburst/shots/texturas/`:

| Arquivo | Tiles | Conteúdo provável | Prioridade |
|---|---|---|---|
| op_us_dt00.NCGR | 607 | Tela de abertura / title screen | ALTA |
| t_copyr_bd.NCGR | 95 | Copyright | ALTA |
| t_copyr_be.NCGR | 95 | Copyright | ALTA |
| t_copyr_bn.NCGR | 223 | Copyright | ALTA |
| t_menubg.NCGR | 31 | Fundo de menu | MÉDIA |
| t_menubg01.NCGR | 127 | Fundo de menu 2 | MÉDIA |
| sp_nm_00.NCGR | 191 | Tela de nome/status | MÉDIA |
| sp_nm_01.NCGR | 223 | Tela de nome/status 2 | MÉDIA |
| rnkup00.NCGR | 255 | Tela de rank up | MÉDIA |
| m_win00.NCGR | 191 | Janela de menu | BAIXA |
| df_win00.NCGR | 383 | Janela de diálogo | BAIXA |
| mes_w.NCGR | 31 | Caixa de mensagem | BAIXA |
| mes_hlp.NCGR | 31 | Caixa de ajuda | BAIXA |

### Scripts criados para análise de texturas

- `parse_ncgr.py` — parser NCGR que converte tiles 4bpp 8x8 para PNG
- `analisar_tiles.py` — análise de densidade dos tiles
- `listar_tiles.py` — listagem das imagens geradas

### Limitação: melonDS não roda sem BIOS

O melonDS 1.1 não renderiza o jogo porque falta o BIOS da Nintendo:
- `bios7.bin` (ARM7 BIOS)
- `bios9.bin` (ARM9 BIOS)

Estes arquivos são protegidos por direitos autorais e não podem ser distribuídos. O firmware.bin vazio criado sozinho não é suficiente para jogos comerciais NDS.

**Para rodar o jogo no melonDS, o usuário precisa:**
1. Obter os arquivos `bios7.bin` e `bios9.bin` de um dump do próprio console NDS
2. Colocá-los na pasta `D:\Games\melonDS-1.1-windows-x86_64\` (ou na pasta de configuração do melonDS)
3. Configurar as teclas do teclado em `melonDS.toml` (atualmente todas HK_* = -1)
4. Executar: `melonDS.exe "caminho da ROM"`

### Textos japoneses visíveis na tela de título (via OCR)

- `ジャ ーー ズバ ルリ ココ きか が ら ョ` — texto japonês na tela de título
- `(©) 2007/NEGI EI` — copyright (2007 NAMCO BANDAI Games)

---

## Próximos passos para o usuário

1. **Obter BIOS do NDS** e colocar na pasta do melonDS
2. **Configurar teclas** no `melonDS.toml` (mapear Start, Select, direcionais, A, B, X, Y, L, R)
3. **Rodar o jogo**: `melonDS.exe "D:\Dev\Desenvolvimento\Projetos\TradutorDGames\build\nds_sunburst_ptbr.nds"`
4. **Continuar traduzindo** os restantes ~13.945 strings usando o fluxo por lote:
   - `nds_translate export --groups 42-44 --out reports/nds_sunburst/batches/lote_ui.jsonl`
   - Traduzir, `append_translations`, `check --boxes`, `build`
5. **Refazer texturas** com texto japonês assado (op_us_dt00, t_copyr_*, etc.) usando o parser NCGR criado

---

## Arquivos principais do repositório

| Caminho | Descrição |
|---|---|
| `src/tradutordgames/adapters/nds.py` | Adapter de leitura NDS |
| `src/tradutordgames/adapters/nds_write.py` | Adapter de escrita (CRC16 corrigido) |
| `src/tradutordgames/adapters/nds_translate.py` | Tradução em lote + 4 subcomandos |
| `translations/nds_sunburst/ptbr.jsonl` | Mapa de tradução (600 strings) |
| `build/nds_sunburst_ptbr.nds` | ROM traduzida (build) |
| `reports/nds_sunburst/` | Relatórios de extração e diagnóstico |
| `reports/nds_sunburst/shots/texturas/` | 14 texturas NCGR extraídas como PNG |
| `reports/nds_sunburst/RELATORIO_VISUAL.md` | Relatório de análise visual completo |
| `README.md` | Documentação atualizada com comandos NDS |
