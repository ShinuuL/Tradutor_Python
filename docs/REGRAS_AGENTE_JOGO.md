# Regras do agente — manipular o jogo e validar a tela (melonDS)

Este documento é a fonte das regras expostas pelo servidor MCP via resource
`emulador://regras` e prompt `validar_tela`. Ele orienta o orquestrador e os
agentes que usam as tools `emu_*` para **jogar o jogo de verdade** e validar
a tradução na tela.

Base: regras do `check_translation` (`src/tradutordgames/adapters/nds_translate.py`),
`docs/cuidados_agentes.md`, o estilo corrente de `translations/nds_sunburst/ptbr.jsonl`
e o `RELATORIO_FINAL_TRADUCAO.md`.

---

## 1. O que as tools fazem (e o que não fazem)

- As tools `emu_*` **só enviam input** (teclas/toque) e **capturam a janela**
  do emulador. Nenhuma delas escreve em arquivo do jogo ou da tradução.
- Escrita em arquivo continua **somente** em `apply_files`/`restore`, com o
  gate `i_approve_write_game_files=true` (dry-run por padrão).
- Saídas das tools ficam em `reports/emu/` (screenshots) dentro da raiz do
  projeto — nunca na pasta do jogo.

## 2. Regra de ouro — validação em tela

1. **Nunca declare "tela validada" sem um screenshot associado** (caminho em
   `reports/emu/*.png`). Sem evidência, não aconteceu.
2. Loop obrigatório: **ação → screenshot → análise → próxima ação**.
   Depois de `emu_press`/`emu_click`, sempre `emu_screenshot` antes de julgar.
3. **O agente tem que jogar por um tempo**: percorra pelo menos
   título → menu → diálogo → batalha/item antes de concluir uma rodada de
   validação. Bugs de layout e de tradução aparecem em uso real, não em
   análise estática.
4. Checklist de bugs a procurar em cada screenshot:
   - texto cortado / estourando a caixa (linha larga demais);
   - linha a mais em relação ao original (quebra de `{BR}` errada);
   - caractere sem glifo (quadrado `□` ou `?`) — acentos ausentes na fonte;
   - resíduo de japonês (texto não traduzido ou pontuação fullwidth `！？`);
   - caixa/sobreposição de sprites cobrindo texto;
   - tradução vazia ou `...` no lugar de texto;
   - erro de gramática/acentuação só visível no contexto da tela.

## 3. Regras de tradução e gramática PT-BR

### 3.1 Tags e placeholders — nunca traduzir

- A **sequência de tags** da tradução deve ser idêntica à do original:
  `{BR}`, `{END}`, `{TERM}` e tags `{0xXXXX}` (regra `tag_sequence` do check).
- Placeholders de largura (`{0xFFED}` = nome do jogador, `{0x00F9}`…`{0x0100}`,
  `{0xFFF2}`) são medidos como 48 px e **nunca** traduzidos/removidos.
- Comandos de engine/parametrização, ex.: `PA_INIT 5 40 横 0` — traduzir
  **apenas o texto visível em japonês**, jamais o comando (ver
  `docs/cuidados_agentes.md`).
- Nomes próprios vão em romaji/ingles, **sem colchetes** em volta.

### 3.2 Caixa de texto (check_translation — 6 regras)

| Regra | Limite |
| --- | --- |
| Largura por linha | ≤ 192 px com os avanços da fonte do jogo |
| Número de linhas | ≤ linhas do original (+ `--max-extra-lines`) |
| Linha vazia | só permitida se a linha correspondente do original for vazia |
| Espaços | sem espaço sobrando nas pontas de nenhuma linha |
| Glifo | todo caractere precisa existir na fonte (`caractere sem glifo` = erro) |
| Tradução vazia | reprovada |

`build` **aborta** se qualquer string estiver com erro — corrija antes de montar.

### 3.3 Gramática e pontuação PT-BR

- **Pontuação JP → PT**: `。`→`.`, `、`→`,`, `！`→`!`, `？`→`?`, `…`→`...`.
  Pontuação fullwidth JP (`！`/`？`) **não existe na fonte e é sempre erro**
  (ver `docs/investigation_nds_sunburst.md`).
- Sem espaço **antes** de `, . ; : ! ?`; espaço **depois**.
- Vírgula antes de `mas`, `porém`, `contudo` e após interjeição; sem vírgula
  entre sujeito e verbo.
- Reticências sempre como `...` (três pontos) — mesmo estilo do `ptbr.jsonl`;
  aspas retas `"` (a fonte não tem aspas tipográficas).
- Tratamento consistente: `você` (nunca `vc`); honoríficos do original
  traduzidos como tratamento (`さん` → `senhor/senhora` ou nome, conforme o
  contexto), sem "-chan"/"-kun".
- Manter o registro do original (formal/informal, tom de fala do personagem).
- **Números e moedas** como no original, só trocando a unidade
  (`50,000円` → `50.000 ienes` se o padrão do jogo usar ponto).
- Não inventar conteúdo: original `...` → `...`; placeholder → placeholder.

### 3.4 Consistência — consulte a TM antes

- Antes de traduzir um termo repetido (UI, item, técnica de Digimon), rode
  `tm_lookup` com o texto-origem: mesma origem ⇒ **mesmo alvo** em todo o
  jogo. A consistência vale mais que a beleza isolada de uma frase.

## 4. Playbook de comandos — jogar para achar bugs

Ordem típica de uma rodada:

```text
1. emu_status                 # janela rodando? painéis calculados? foco?
2. emu_focus                  # traz a janela para frente (input exige foco)
3. emu_screenshot             # evidência inicial (boot/título)
4. emu_press ["START"]        # entra no jogo
5. emu_play <sequência>       # navega com esperas fixas e screenshots no meio
6. emu_screenshot             # valide cada tela nova antes de seguir
```

Exemplo de sequência para `emu_play` (JSON array de passos):

```json
[
  {"op": "wait", "ms": 1500},
  {"op": "screenshot", "label": "titulo"},
  {"op": "press", "buttons": ["A"], "hold_ms": 80},
  {"op": "wait", "ms": 900},
  {"op": "screenshot", "label": "menu_principal"},
  {"op": "press", "buttons": ["DOWN"], "repeat": 2},
  {"op": "wait", "ms": 300},
  {"op": "click", "x": 128, "y": 96},
  {"op": "wait", "ms": 800},
  {"op": "screenshot", "label": "dialogo"}
]
```

Temporização (o jogo roda a ~60 fps):

| Situação | Espera sugerida |
| --- | --- |
| Transição de tela/cena | 800–1500 ms |
| Avançar fala de diálogo (A) | 400–700 ms |
| Menu (mover + confirmar) | 300–500 ms |
| Logo/boot do jogo | 2000–4000 ms |

Toque = `emu_click(x, y)` com coordenadas da **tela inferior** do DS
(0..255 × 0..191). O melonDS converte mouse em stylus automaticamente; o
clique no quadrante da tela inferior já vira toque na posição correspondente.

## 5. Determinismo e replay

- **Savestates são os checkpoints**: `emu_state_save(slot)` (Shift+F1..F8) em
  pontos-chave e `emu_state_load(slot)` para reproduzir exatamente a mesma
  cena antes de um bug — a mesma sequência + o mesmo state = o mesmo cenário.
- `emu_play` devolve um **log de passos** (op, resultado, screenshots) — cole
  esse log no relatório para o replay ser possível.
- A janela deve permanecer no mesmo tamanho durante a sessão (o mapeamento
  de cliques é recalculado a cada ação, mas cenários diferentes quebram o
  replay).

## 6. Relatório de bugs de tela

Cada bug registrado leva:

```text
tela | grupo/indice | original (jp) | tradução (pt) | problema | screenshot
```

- `problema` usa o checklist do item 2 (corte, linha a mais, glifo, JP
  residual, sobreposição, gramática).
- O `screenshot` é obrigatório — anexe o caminho em `reports/emu/`.
- Correção de arquivo de tradução (`ptbr.jsonl`) só com aprovação do dev;
  o agente de tela **reporta**, não reescreve.
