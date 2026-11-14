# Plano: subcomandos `stats`, `kanji`, `dupes` e `placeholders` do `nds_translate`

Estado: **esqueleto, nada implementado**. Este documento existe para pedir a
aprovacao da opcao B (criar subcomandos e relatorios novos). Nenhuma linha de
`src/tradutordgames/adapters/nds_translate.py` foi alterada para isso.

Relacionado: `docs/investigation_nds_sunburst.md`, secoes 3.3, 4.1, 4.2, 9 e 11.

---

## 1. Regras comuns aos quatro

| Regra | Decisao |
| --- | --- |
| Escreve na ROM? | **Nunca.** So le `--rom` via `NdsRom`. |
| Escreve arquivo? | So quando `--out` (ou `--emit-skip`) for passado. Sem a flag, imprime no stdout. |
| Destino padrao | `reports/nds_sunburst/<comando>.<ext>` (gitignored). `build/` continua sendo o unico lugar de ROM de trabalho. |
| Mapa de traducao | `--map` e opcional; quando presente, o comando cruza com `load_map` (leitura). Nenhum comando reescreve o mapa. |
| Codigo de saida | `0` sempre que a leitura deu certo (sao comandos de diagnostico). `1` para erro de ROM/formato. |
| Dependencias | Biblioteca padrao apenas, como o resto do modulo. |
| Ligacao com o `check` | Nenhuma regra do `check` muda; os subcomandos so produzem insumo para ele. |
| Testes | Fixtures sinteticas de `tests/test_nds_translate.py` (ROM `_rom` do `test_adapter_nds_write.py`) + teste opt-in na ROM real. |

Todos reaproveitam `_load_document(rom_path)`, que ja entrega
`(NdsRom, MsgDocument, NttFont)`.

---

## 2. `stats` - panorama do MSG.PAK

Objetivo: responder "quanto falta e onde" numa unica passada, sem precisar do
`--boxes` do `check` nem de script avulso.

```powershell
py -3.14 -m tradutordgames.adapters.nds_translate stats `
  --rom "<ROM>" --map translations\nds_sunburst\ptbr.jsonl `
  --out reports\nds_sunburst\stats.md
```

Argumentos: `--rom` (obrigatorio), `--map` (opcional), `--out` (opcional, `.md`
ou `.json`), `--json` (stdout em JSON em vez de tabela).

Por grupo, na saida de texto:

| Coluna | Como e calculado |
| --- | --- |
| `strings` | `len(document.groups[g])` |
| `unicas` | textos distintos depois de `strip()` |
| `chars` | soma de `len(text)` (codigos `u16`, ja sem terminador) |
| `px_max` | maior `line_width` entre as linhas do grupo, com `glyph_advances(font, build_glyphs(font))` |
| `ok/rev/skip/todo` | contagem pelo `status` do mapa (`todo` = par ausente) |
| `kanji` | ocorrencias de `0x00F6..0x013B` |
| `tags` | ocorrencias de `0xFFE9..0xFFF2` + `0x00F9..0x0100` + `{BR}` |

Totais no fim: strings, unicas, chars, kanji, tags e o `%` de cobertura geral.
Como o documento so e lido, o comando nao depende de `apply_translations`.

---

## 3. `kanji` - inventario por contexto

Objetivo: fechar a identidade dos **48 codigos** de kanji em uso (4.143
ocorrencias) que hoje saem como `{0xXXXX}` - pendencia 1 da investigacao.

```powershell
py -3.14 -m tradutordgames.adapters.nds_translate kanji `
  --rom "<ROM>" --min 3 --contexts 5 `
  --out reports\nds_sunburst\kanji.md
```

Argumentos: `--rom` (obrigatorio), `--min` (ocorrencias minimas, padrao `1`),
`--contexts` (exemplos por codigo, padrao `5`), `--out` (`.md`, `.jsonl` ou
`.csv`), `--groups` (mesmo parser `_parse_groups` do `export`).

Algoritmo:

1. varre `document.groups` e tokeniza cada string com `tokenize`;
2. conta todo token `{0xXXXX}` com `0x00F6 <= codigo <= 0x013B`;
3. guarda ate `--contexts` exemplos: trecho do texto com o token **no lugar**,
   mais `group`/`index`, ordenados por frequencia;
4. sai ordenado por ocorrencias (desc) e depois por codigo.

Linha de saida (JSONL): `{"code": "0x0133", "ocorrencias": 505, "strings": 412,
"grupos": [1,2,...], "exemplos": [{"group": 39, "index": 7, "text": "..."}]}`.

O comando **nao** tenta adivinhar o kanji nem mexe na tabela `GLYPHS`; ele so
organiza a evidencia. Preencher a leitura e decisao do dev (vira `note` no mapa).

---

## 4. `dupes` - duplicatas para memoria de traducao

Objetivo: atacar a pendencia 5 (14.545 strings, 11.909 textos unicos). Quiz e
dialogo repetem muito; traduzir uma vez e propagar economiza a maior parte do
trabalho manual.

```powershell
py -3.14 -m tradutordgames.adapters.nds_translate dupes `
  --rom "<ROM>" --map translations\nds_sunburst\ptbr.jsonl --min 2 `
  --out reports\nds_sunburst\dupes.jsonl
```

Argumentos: `--rom` (obrigatorio), `--map` (opcional), `--min` (tamanho minimo do
grupo, padrao `2`), `--out` (`.jsonl` ou `.md`).

Algoritmo:

1. agrupa por texto **cru** (`jp`), sem normalizar pontuacao - normalizar
   esconderia diferencas de espaco que o `check` depois reprova;
2. mantem so clusters com `count >= --min`;
3. para cada cluster, se algum membro do mapa tem `pt` e `status` `ok`/`review`,
   copia esse `pt` para o campo `sugestao` (o primeiro encontrado, com a chave de
   origem em `sugestao_de`).

Saida por cluster: `{"jp": "...", "count": 18, "keys": [[39,7],[42,1],...],
"sugestao": "...", "sugestao_de": [39,7]}`.

**Nao** grava nada no mapa: aplicar a propagacao seria escrita em
`translations/`, o que exige aprovacao propria. O `dupes` so mostra quanto se
ganha (strings distintas e cobertura potencial).

---

## 5. `placeholders` - strings que nao devem ser traduzidas

Objetivo: separar o que e lixo de tela (pendencia 4: 471 `ずかん みしよう` e 64
`データ みにゅうりょく`) para que o tradutor nao gaste tempo nem o `build`
abaixe a cobertura.

```powershell
py -3.14 -m tradutordgames.adapters.nds_translate placeholders `
  --rom "<ROM>" --out reports\nds_sunburst\placeholders.csv `
  --emit-skip reports\nds_sunburst\skip.jsonl
```

Argumentos: `--rom` (obrigatorio), `--out` (`.csv`, `.jsonl` ou `.md`),
`--emit-skip` (grava linhas de mapa com `status: "skip"` - arquivo **separado**,
nunca o mapa principal), `--pattern` (regex extra, opcional).

Regras de deteccao (cada linha traz o motivo):

| Motivo | Regra |
| --- | --- |
| `vazio` | texto so com espacos |
| `so_tags` | depois de tirar tags, nao sobra caractere |
| `so_digitos` | sobra apenas digitos, `/`, `%`, `:` ou espaco |
| `enca_nao_usada` | contem `ずかん みしよう` |
| `entrada_dados` | casa `^データ みにゅうりょく[0-9]{4}$` |
| `repeticao` | mesmo caractere repetido 4+ vezes (padding) |
| `custom` | casa o `--pattern` informado pelo dev |

Saida CSV: `group,index,motivo,texto`. Com `--emit-skip`, cada par vira
`{"group": G, "index": I, "jp": "...", "pt": "", "status": "skip"}` no arquivo
indicado; a fusao com `ptbr.jsonl` e manual (ou um `export --map` futuro), para
que o mapa versionado so mude com aprovacao do dev.

---

## 6. Impacto no modulo existente

Nenhuma funcao publica muda de contrato. A implementacao acrescenta:

- um helper privado `_iter_entries(document)` (grupo, indice, texto) usado pelos
  quatro comandos;
- tres subparsers novos em `_parse_args` e tres ramos em `main`;
- o import de `build_glyphs` ja existe no modulo.

`__all__` ganha apenas o que virar API reutilizavel (`stats`, `kanji_report`,
`find_duplicates`, `find_placeholders`), se o dev quiser testar as funcoes
direto - os testes conseguem cobrir tudo pela CLI de qualquer forma.

## 7. Testes previstos

| Teste | O que confere |
| --- | --- |
| `stats` em ROM sintetica | totais de strings/unicas e a contagem de status |
| `kanji` | conta `0x00F6..0x013B` (que inclui `0x00F9..0x0100`, glifos visiveis) |
| `dupes` | cluster com 3 ocorrencias, `--min 4` esvazia a saida |
| `placeholders` | os cinco motivos em strings montadas; `--emit-skip` nao toca o mapa |
| opt-in na ROM real (`TRADUTORDGAMES_NDS_ROM`) | `stats` bate com 14.545 strings e 11.909 unicas; `kanji` acha 48 codigos |

---

## 8. O que falta decidir (aprovacao B)

1. Confirmar os quatro nomes e os argumentos acima.
2. Confirmar `reports/nds_sunburst/` como destino padrao dos relatorios.
3. Confirmar que `--emit-skip` escreve arquivo separado (e nao o `ptbr.jsonl`).
4. Dizer se o `stats --json` precisa seguir algum schema ja usado nos outros
   relatorios do repositorio.
