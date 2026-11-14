# Continuidade e armadilhas — TradutorDGames

> Escrito em 21/10/2026 a partir de: (a) mapeamento estático do repositório, (b) execução real do
> importador/pytest/MCP, e (c) uma tradução completa de um jogo Unity comercial (build Windows)
> feita na mesma data, que expôs exatamente o que a camada Unity deste projeto ainda não cobre.
>
> **Este arquivo substitui o `README.md` para efeito de retomada.** O README descreve uma GUI, um
> `translation_reference/` e um build PyInstaller que **não existem mais** (removidos nos commits
> `4ce75ca` e `01ea0ff`). Ver §6.4.
>
> **Onde começar, em ordem:** (1) `docs/PLAYBOOK_TRADUCAO_UNITY.md` — o método operacional para
> traduzir um jogo Unity sem repetir os erros; (2) este arquivo, §7, quando algo der errado;
> (3) `tools/unity/` — os scripts reais que executaram o método, com `README.md` próprio.

---

## 1. TL;DR

1. **Estava quebrado; foi desbloqueado em 21/10 (P0).** `import tradutordgames.pipeline` falhava e
   **8 arquivos de teste não coletavam**. Causa: refatoração "Etapa 3a" interrompida (§3).
   Estado atual: **499 coletados, 498 passed, 1 xfailed, 40 subtests, ~11 s** (§2.1).
2. **Como foi desbloqueado**: `git stash push -m "etapa3a-incompleta" -- src/tradutordgames/pipeline.py`
   restaurou o arquivo do HEAD; a tentativa ficou guardada em `stash@{0}` (§4, rota A).
3. **O MCP está inteiro**: as 7 tools respondem. `apply_files` e `restore` exigem
   `i_approve_write_game_files=true` por desenho (`server.py:787-791`, `:839-843`) — sem a flag
   recusam antes de qualquer escrita. `scan_game` recusa varrer a raiz do projeto (§6.2 #5).
4. **A camada Unity atual é heurística** (varredura de int32 a cada 4 bytes) e **não serve** para
   o tipo de jogo traduzido nesta sessão. O que falta está em §7, com as armadilhas medidas.
5. **Nunca rode pelo `.venv`**: ele não tem `pytest` nem o pacote. Use o `py -3.14` global, que tem
   o pacote instalado em modo editable apontando para `src/` (§5).
6. **Novo em 23/10**: o ferramental da sessão Unity saiu do `%TEMP%` e está versionado em
   `tools/unity/` (33 scripts + dados de exemplo); o método está em
   `docs/PLAYBOOK_TRADUCAO_UNITY.md`. Os quatro untracked da raiz/pacote foram arquivados em
   `tools/_archive/etapa3a/` (§3, §9-P1).

---

## 2. Estado em 21/10

### 2.1 Situação atual (após a P0 — rota A do §4)

```
py -3.14 -c "import tradutordgames.pipeline"
  OK  (cmd_apply / cmd_restore / cmd_apply_cli / cmd_restore_cli presentes)

py -3.14 -m pytest --collect-only -q
  499 tests collected in 1.49s          # 0 errors

py -3.14 -m pytest -q
  498 passed, 1 xfailed, 40 subtests passed in 11.57s

git status --short
  ?? docs/CONTINUIDADE_E_ARMADILHAS.md
  ?? src/tradutordgames/core.py
  ?? src/tradutordgames/game_apply.py
  ?? tmp_apply.py
  ?? tmp_cmd_apply.txt

git stash list
  stash@{0}: On main: etapa3a-incompleta
```

O `1 xfailed` **não é desleixo**: é defeito conhecido e real, escrito como
`@unittest.expectedFailure` para não passar em silêncio — `//` numa tradução não é escapado por
`escape_xunity` e o leitor do XUnity descarta a linha inteira (§6.3 #21).

### 2.2 As 7 tools MCP (após a P0)

Todas as referências `server.py` são `src/tradutordgames/mcp_server/server.py`.

| Tool MCP | Linha | Estado |
|---|---|---|
| `ping` | `server.py:368` | OK (`pong`) |
| `mcp_status` | `server.py:374` | OK (`project=TradutorGames`, `server_version=0.4.0`, `mcp_sdk=v2`, `tdg_modules=ok`) |
| `scan_game` | `server.py:391` | OK, mas recusa varrer a raiz do projeto ou um ancestral (§6.2 #5) |
| `tm_lookup` | `server.py:492` | OK |
| `preview_pending` | `server.py:530` | OK |
| `apply_files` | `server.py:722` | OK — exige `i_approve_write_game_files=true` (`server.py:787-791`) |
| `restore` | `server.py:814` | OK — exige a mesma flag (`server.py:839-843`) |

### 2.3 Diagnóstico do estado anterior (como estava antes da P0)

```
py -3.14 -c "import tradutordgames.pipeline"
  ImportError: cannot import name 'cmd_apply' from 'tradutordgames.game_apply'
  (pipeline.py:125)

py -3.14 -m pytest --collect-only -q
  364 tests collected, 8 errors
  ERROR tests/test_apply_manifest_migration.py
  ERROR tests/test_apply_restore.py
  ERROR tests/test_cli_events.py
  ERROR tests/test_global_tm_chain.py
  ERROR tests/test_name_repair.py
  ERROR tests/test_no_tokens_lowcost.py
  ERROR tests/test_retry_selection.py
  ERROR tests/test_translate_cli.py

git diff --stat
  src/tradutordgames/pipeline.py | 140 ++++++++++---------------
  1 file changed, 36 insertions(+), 104 deletions(-)

git status
  M  src/tradutordgames/pipeline.py
  ?? src/tradutordgames/core.py
  ?? src/tradutordgames/game_apply.py
  ?? tmp_apply.py
  ?? tmp_cmd_apply.txt
```

**Por que o servidor subia mesmo quebrado:** o pipeline é importado *dentro* de
`_require_translate_game_text()` (`server.py:660`) e `_require_apply_module()` (`:676`). O
`ImportError` só aparecia na chamada das tools (`server.py:554`, `:794`, `:846`) — nunca no boot.

---

## 3. Causa raiz: a "Etapa 3a" parou no meio

O commit `3c7ae93` (HEAD) tem `pipeline.py` com 3.096 linhas e **tudo local**. A working tree
**tinha** 3.028 linhas e delegava parte para dois módulos novos; hoje o arquivo voltou ao HEAD e o
diff está guardado em `stash@{0}` (P0, §2.1). As referências de linha de §3.1–§3.3 são **do estado
quebrado** (o do stash), não do arquivo atual. O corte foi feito em três pedaços e só dois chegaram:

### 3.1 `core.py` (novo, 171 linhas) — constantes e helpers "movidos"

Docstring diz "lógica não foi alterada, apenas movida" (`core.py:1-7`). **Não é verdade**: três
assinaturas divergem do uso real.

| Símbolo | `core.py` | Quem chama | Resultado |
|---|---|---|---|
| `_legacy_or_result` | 1 parâmetro (`core.py:42`) | 2 argumentos (`pipeline.py:1245`) | `TypeError` |
| `_emit_command_result` | `(writer, event, exit_code, counts, artifacts, message="", **extra)` (`core.py:46-54`) | `emit_artifacts=` em `pipeline.py:1967` e `:2001`; **dois posicionais** em `:2236` e `:2339` | `TypeError: unexpected keyword argument 'emit_artifacts'` (1967/2001) e `TypeError: missing required positional arguments` (2236/2339) |
| `_safe_game_path` | **levanta** `CliError` (`core.py:106-113`) | testa `if original is None` (`pipeline.py:1343-1344`) | comportamento mudou de "missing" para exceção; o `None` virou código morto |

### 3.2 `game_apply.py` (novo, 196 linhas) — extração truncada

- Define só `load_manifest` (`:50`), `normalize_manifest_entries` (`:58`), `_merge_manifest_entries`
  (`:93`) e `cmd_restore_cli` (`:165`).
- `__all__` (`:40-47`) e o import em `pipeline.py:125-132` exigem `cmd_apply`, `cmd_restore` e
  `cmd_apply_cli` — **que não existem**. É a causa do `ImportError`.
- O bloco de `argparse` de `cmd_apply_cli` foi colado **dentro** de `_merge_manifest_entries`,
  depois do `return` (`game_apply.py:117` → `:119`). Fica inalcançável, referencia `argv` e
  `cmd_apply` indefinidos, e **é sintaticamente válido** — por isso o erro só aparece no import,
  nunca no `py_compile`.
- `:50-117` **repete os mesmos corpos** de `pipeline.py:1014-1081` e `:1087-1122`, com docstrings
  reduzidas — é duplicação, não movimentação (e as duas funções de caminho, `:1022`/`:1035`, nem
  foram copiadas).

### 3.3 `pipeline.py` (estado do stash) — removeu, mas não apagou

- Removeu constantes/classes/helpers e passou a importar de `core` (`:100-122`) e `game_apply`
  (`:125-132`). **Hoje revertido**: o arquivo em disco é o do HEAD.
- **Manteve** as definições originais: `load_manifest` (`:1014`), `_canonical_path` (`:1022`),
  `_same_path` (`:1035`), `normalize_manifest_entries` (`:1042`), `_merge_manifest_entries`
  (`:1087`), `MANIFEST_ENTRY_FIELDS` (`:1084`, duplicando `core.py:146`), `cmd_apply` (`:1216`),
  `cmd_restore` (`:1714`), `cmd_apply_cli` (`:1924`), `cmd_restore_cli` (`:1971`).
- **Atenção às duas de caminho**: `pipeline.py:1022` e `:1035` **sombreiam** os imports de
  `core.py` (`:114`/`:119`) e **não são equivalentes** — `core._same_path` usa `samefile` com
  fallback `normcase`, a cópia local usa só `normcase` (`pipeline.py:1039`). Apagar "porque é
  duplicata" muda comportamento.
- Resultado: import quebrado **e** código duplicado convivendo com o novo.

### 3.4 `tmp_apply.py` / `tmp_cmd_apply.txt` — scratch, não código vivo

São o corpo de `cmd_apply` extraído (`tmp_apply.py` = **300 linhas**; `tmp_cmd_apply.txt` =
**301**, só um newline a mais no fim).
**Nada em `src/` os importa.** O único `tmp_apply` em teste é `tests/test_apply_restore.py:29`
`WORK = HERE / "tmp_apply"` — um diretório de trabalho, homônimo por acaso.
Servem como **fonte de recuperação** do corpo original; depois de concluir a extração, apagar.
Hoje ficam untracked para sempre porque `.gitignore:22` é `tmp_*/` (casa diretório, não arquivo).

---

## 4. Duas rotas de recuperação (escolha uma, não as duas)

### Rota A — desbloquear agora (**executada em 21/10, ~10 min**)

```powershell
cd D:\Dev\Desenvolvimento\Projetos\TradutorDGames
# guarda a tentativa para não perder o diff (o stash JÁ restaura o arquivo do HEAD)
git stash push -m "etapa3a-incompleta" -- src/tradutordgames/pipeline.py
# (o `git checkout --` é redundante depois do stash)
# core.py e game_apply.py ficam untracked, sem atrapalhar
py -3.14 -m pytest --collect-only -q     # 499 collected, 0 errors
py -3.14 -m pytest -q                    # 498 passed, 1 xfailed, 40 subtests
```

Resultado real: `pipeline.py` voltou a 3.096 linhas, `git diff --stat` vazio, e
`cmd_apply`/`cmd_restore`/`cmd_apply_cli`/`cmd_restore_cli` presentes.

**Aceite (atingido):** `0 errors` na coleta e suíte verde. O MCP deixou de quebrar em
`preview_pending`/`apply_files`/`restore`.

**Para retomar a tentativa depois:** `git stash pop stash@{0}` (mas antes leia §3.1 — o stash
reintroduz o `ImportError` até a rota B ser concluída).

### Rota B — terminar a extração (depois, com calma)

1. Mover para `game_apply.py` os corpos de `cmd_apply` (`pipeline.py:1216`), `cmd_restore`
   (`:1714`), `cmd_apply_cli` (`:1924`), `cmd_restore_cli` (`:1971`) — `tmp_apply.py` tem o corpo
   de `cmd_apply` pronto.
2. **Uniformizar as assinaturas** (§3.1) e ajustar todos os call sites listados.
3. Decidir o contrato de `_safe_game_path`: ou volta a devolver `None`, ou o pipeline passa a
   capturar `CliError`. Não deixar os dois.
4. Apagar de `pipeline.py` as definições duplicadas, `MANIFEST_ENTRY_FIELDS` (`:1084`) e
   `_canonical_path` (`:1022`) / `_same_path` (`:1035`) — **mas antes** comparar: `core._same_path`
   usa `samefile` + fallback `normcase` (`core.py:123-127`), a cópia local só usa `normcase`
   (`pipeline.py:1039`). Trocar uma pela outra muda comportamento em junction/symlink.
5. Apagar `tmp_apply.py` e `tmp_cmd_apply.txt`.

**Aceite:** `0 errors` + suíte verde + `grep -c "def _merge_manifest_entries" src/tradutordgames/*.py`
→ 1 **e** `grep -c "def _same_path" src/tradutordgames/*.py` → 1.

---

## 5. Como rodar (fatos, não README)

| Item | Fato |
|---|---|
| Python | `py -3.14` = **3.14.6**, com `pytest 9.1.1` e o pacote **instalado em editable** apontando para `src/` (`tradutordgames.__file__` → `...\src\tradutordgames\__init__.py`) |
| `.venv` | Python 3.14.6, **sem pytest e sem `tradutordgames`** → não use |
| Testes | `py -3.14 -m pytest -q` (na raiz). `pyproject.toml:36-37` já define `pythonpath=["src"]` e `-p no:cacheprovider` |
| Requisito declarado | `pyproject.toml:9` exige `>=3.11`; o README diz "3.14+" — conflito a resolver |
| MCP (stdio) | `py -3.14 -m tradutordgames.mcp_server.server` (o módulo tem `if __name__ == "__main__": main()`) |
| CLI | `py -3.14 -m tradutordgames.pipeline <apply|restore|retry|reapply|no-tokens|low-cost|discover-models>`. **Sem subcomando = tradução** |
| Docker | `.opencode/.mcp.json` monta **só** `reports/` em `/app/reports` → `scan_game` com caminho de jogo do host **não funciona** dentro do container |
| Mesmo comando, outra máquina | `pipeline.py:41-46` grava caminho absoluto canônico nos manifestos → manifesto não é portátil |

Saídas que sustentam a tabela:

```
py -3.14 -c "import tradutordgames; print(tradutordgames.__file__, tradutordgames.__version__)"
  ...\src\tradutordgames\__init__.py 0.4.0
py -3.14 -m pytest --version
  pytest 9.1.1

.venv\Scripts\python.exe -m pytest --version
  No module named pytest
.venv\Scripts\python.exe -c "import tradutordgames"
  ModuleNotFoundError: No module named 'tradutordgames'

docs\glossary.txt
  12.234 bytes, primeiros: FF FE 33 00 32 00 20 00   (UTF-16 LE + BOM)
```

---

## 6. Armadilhas do repositório

### 6.1 Quebram agora

| # | Armadilha | Evidência | Ação |
|---|---|---|---|
| 1 | Import do pipeline | `pipeline.py:125` + `game_apply.py:117` | §4 |
| 2 | 3 assinaturas divergentes em `core.py` | §3.1 | §4 |
| 3 | `_safe_game_path` mudou de `None` para exceção | `core.py:106` vs `pipeline.py:1343` | decidir contrato |

### 6.2 Silenciosas (dão resultado errado **sem** erro — as piores)

| # | Armadilha | Evidência | Efeito |
|---|---|---|---|
| 4 | SQLite do MCP aberto com `immutable=1` | `server.py:245` (`file:...?mode=ro&immutable=1`) | **ignora `-wal` não checkpointado** → falso "miss" de TM em `tm_lookup` |
| 5 | `scan_game` recusa varrer a raiz do projeto **ou um ancestral dela**, porque a saída cairia dentro da árvore varrida (`out_base.is_relative_to(game_root)`, `server.py:424`; `out_base` é sempre `PROJECT_ROOT/reports/mcp_scan/…`, `server.py:193-200`). A mensagem do código (`server.py:426-427`) sugere "raiz contém `reports/`", o que é impreciso | `server.py:424-428` | varrer a própria raiz do projeto sempre falha — e o erro explica errado o motivo |
| 6 | O scan **não inclui `.js` por padrão** (correto), mas quem pedir `--include-ext js` cai num filtro estreito | `scanner.py:28-30`; `appliers.py:581` só bloqueia `www/js/` | jogo Electron/NW.js quebra se `.js` entrar no scan |
| 7 | Timeout tenta só 1 vez | `llm_engine.py:79` `_MAX_TIMEOUT_ATTEMPTS = 1` | modelos lentos falham e viram `failed` |
| 8 | Newlines reais viram `<br>` no envio | `llm_engine.py:48-50`, sentinel em `:119` | mexer sem entender corrompe parágrafos |
| 9 | `_DEFAULT_TM_DIR = "reports/tm"` (`tm_db.py:38`) é **código morto**: o seed real usa `self.db_path.parent` (`tm_db.py:114`) e o CLI não define default (`pipeline.py:1847`, `--tm default=None`) | `grep _DEFAULT_TM_DIR` → 1 ocorrência (só a definição) | quem "consertar" a constante perde tempo; a TM só é achada se `--tm`/`--tm-db` apontarem certo |
| 10 | Nenhum validator por engine é chamado em **produção** | properties `.validator` existem nos 4 adapters; só `tests/test_validators.py:395-413` as consome | validação de placeholder por engine é decorativa no fluxo real |
| 11 | `scanner_integration` fixa `"extension": ".rpy"` (`:46`) e `priority: 95` (`:50`) | `adapters/scanner_integration.py` | adapter "genérico" só devolve Ren'Py |
| 12 | `coverage.py` avisa: reimplementar o resolver gera número falso | `coverage.py:14-17` | 15.425 "irresolvíveis" já aconteceram por isso |
| 13 | `.gitignore:22` `tmp_*/` casa só diretório | `tmp_apply.py` untracked perpétuo | `git status` nunca limpa |
| 14 | `docs/glossary.txt` é **UTF-16 LE com BOM** (`FF FE`) | 12.234 bytes, começa `FF FE 33 00` | ler com `encoding="utf-8"` falha ou embaralha |

### 6.3 Unity (heurístico hoje — lê o §7 antes de confiar)

| # | Armadilha | Evidência |
|---|---|---|
| 15 | Varredura de int32 a cada **4 bytes** como se fosse comprimento de string | `unity_extract.py:168` (laço), regra em `:7`/`:112` |
| 16 | Versão do Unity procurada só em `0x20/0x30/0x40` | `unity_extract.py:100-107` (builds com outro header são ignorados em silêncio) |
| 17 | Sem type tree, `m_Name` e `m_text` são indistinguíveis | `unity_extract.py:132-136`, `:251-255` (assumido por design) |
| 18 | `unity_merge` depende de `todo.json` que **nada no repo gera** | `unity_merge.py:3-6`; gerador deletado em `01ea0ff` |
| 19 | `\n` literal (dois caracteres) **não** é convertido — **por design**: os ids 118/119/263/315/321 têm `\n` visível no texto | `unity_merge.py:31-33` — "consertar" esse fold corrompe 5 ids |
| 20 | `unity_verify` é porte manual do C# do XUnity | `unity_verify.py:43-53` — divergir dele invalida a verificação |
| 21 | `escape_xunity` **não escapa `//`** (só `\`, `\n`, `\r` e `=` — `unity_merge.py:126-128`), mas o leitor do XUnity trata `//` como **comentário inline e descarta a linha inteira** → a tradução some em silêncio. O plugin C# escapa `/` (`TextHelper.EscapeNewlines`) | defeito real, fixado como `@unittest.expectedFailure` (`tests/test_unity_escape_and_loader.py:287`) para não passar em silêncio; latente no último jogo (0 ocorrências de `//` em 528 registros) |

### 6.4 Documentação morta (não siga)

> **Atualizado em 23/10**: o `README.md` foi reescrito e agora reflete o estado real
> (biblioteca + MCP, `src/`, 498 passed). O que continua morto/desatualizado está abaixo.

| Arquivo | Problema |
|---|---|
| `README.md` | **resolvido em 23/10** — reescrito; aponta `PLAYBOOK_TRADUCAO_UNITY.md` e `tools/unity/` |
| `ROADMAP.md:38,53` | diz "Fase 6 Unity não iniciada" — mas existem `unity_extract/merge/verify` funcionais |
| `ROADMAP.md:20` | Diz "542 passed, 1 skipped"; hoje a suíte faz **498 passed, 1 xfailed** (o xfail é o bug real do `//`, §6.3 #21). Também afirma "O Tkinter permanece como fallback e `run_scanner_app.bat` não foi removido" — **os dois foram removidos** (`4ce75ca`); não existe `translation_reference/` nem `.bat` na raiz. README e ROADMAP se contradizem: **aqui o ROADMAP está factualmente errado** |
| `src/tradutordgames/mcp_server/README.md:234` | cita `extract_non_english_text.iter_files`, módulo inexistente (é `tradutordgames.scanner`) |
| `docs/CONVENTIONS.md` | normativo, mas escrito para **um** jogo ("Sukidara"), com tabela de nomes daquele jogo |
| `docs/referencia/principais_bibliotecas.md` | notas soltas de C#/Unity, fora do escopo Python |
| `reports/**` | artefatos de execução (gitignored), não documentação |

---

## 7. Unity: o que o repo tem × o que uma tradução real exige

Esta seção vem da sessão de 21/10: jogo Unity comercial (build Windows), 5 CSVs de diálogo,
assets de UI, `Assembly-CSharp.dll` e 54 texturas de interface. Resultado final: 100% da UI em
inglês, com gates numéricos. O objetivo aqui é **não repetir o aprendizado**.

### 7.1 O que existe hoje no repo

`unity_extract.py` (heurística de strings), `unity_merge.py` (monta `translation_map.json` a partir
de `todo.json` + `en_part*.tsv`), `unity_verify.py` (5 níveis, inclui porte do loader do XUnity) e
`coverage.py`. **Nenhum usa UnityPy** (`grep UnityPy|typetree` em `src/` = 0). O caminho implícito é
runtime: XUnity.AutoTranslator + arquivo `jp=en`.

Isso serve para jogos **baseados em texto em arquivo** ou para tradução em runtime. **Não serve**
para: `TextAsset` embutido em `resources.assets`, campo de `MonoBehaviour` em typetree, literal
`ldstr` na DLL, texto **assado em textura** e texto dentro de save.

### 7.2 As camadas reais de texto num jogo Unity (e onde cada uma mora)

| Camada | Onde vive | Como se traduz | Armadilha |
|---|---|---|---|
| `TextAsset` (CSV/JSON/`.txt`) | objeto `TextAsset`, campo `m_Script` (string) | `read_typetree()` → mutar `m_Script` → `save_typetree()` → `env.file.save()` | `env.file.save()` **reescreve o arquivo inteiro** (160 MB). Mudam offsets: nunca use para escrita parcial |
| Campo de `MonoBehaviour` | `MonoBehaviour` + typetree do script | idem, campo a campo | campo `speaker` de exibição é seguro; `speakerKey`/`speakerVisualTable[].speakerKey` **não** (quebra o sprite) |
| Literal de string em C# | heap `#US` da `Assembly-CSharp.dll`, referenciado por `ldstr` | repontar o token `0x70xxxxxx` (índice no `#US`) | patch tem que ser **orientado a site** (varrer todos os corpos e resolver token por token). Editar o heap no lugar erra quando há deduplicação |
| Texto em **textura** (UI/TMP) | bytes de pixel da `Texture2D` (inline ou `.resS`) | redesenhar e escrever só os bytes de pixel | não existe string para procurar; e há **duas mãos de desenho** no mesmo jogo |
| Números/contadores | TMP, objeto separado, desenhado **por cima** | não é textura; vem de código | se você redesenhar a textura com o número, o TMP desenha outro em cima |
| Save | `PlayerPrefs`/arquivo de save | fora de escopo | save antigo pode reintroduzir texto |

### 7.3 Números medidos na sessão (para calibrar esforço)

> **Medido fora deste repositório**, num jogo Unity real, e **não reproduzível aqui**: não há
> `todo.json`, dumps nem relatórios daquela sessão no repo. Serve para calibrar ordem de grandeza,
> não como fato do projeto.

- DLL: **1.333** sites `ldstr`; 288 repontados + 7 in-place, **211 congelados** (decididos), 827 sem
  CJK, **0** CJK sem tratamento. `TypeDef 543/543` e `MethodDef 3833/3833` idênticos ao original.
- Assets de texto: 2.187 unidades em 14 lotes, `MISMATCH 0` no roundtrip de extração.
- Texturas: 54 alvos → **48 RGBA32** (pixel-exato) + **6 DXT1** (reencode BC1).
  - DXT1: só **6–12%** dos blocos 4×4 precisaram ser reencodados; o resto ficou **byte a byte
    original**. Erro médio final 0,13–0,29 (invisível).
- `resources.assets` = 161 MB; `resources.assets.resS` = **6,3 GB** (nunca carregar inteiro).

### 7.4 Armadilhas de Unity medidas (sintoma → causa → regra)

1. **"O texto não existe em lugar nenhum"** → sintoma de texto **assado em textura**. Prove por
   exclusão (varrer todos os arquivos + `.resS` + procurar planilha embutida) antes de acusar bug
   no extrator. Template matching contra o dump falha em arte chapada (score ≤ 0,6).
2. **`obj.get_raw_data()` não tem os pixels no começo** → o typetree do `Texture2D` traz a chave
   `"image data"`. Offset absoluto = `obj.byte_start + raw.find(bytes(tt["image data"]))`, e
   **confirme que é único** (`raw.find(data, off+1) == -1`). Sem essa checagem você escreve no
   lugar errado.
3. **RGBA32 é bottom-up**: `Image.FLIP_TOP_BOTTOM` antes de comparar/gravar.
4. **DXT1 não aceita PNG RGBA in-place** (500×500 RGBA = 1.000.000 B ≠ 125.000 B do DXT1). Precisa
   de encoder BC1. Reencode só os blocos alterados preserva a qualidade do resto.
5. **`texture2ddecoder.decode_bc1` devolve BGRA e em ordem de arquivo (bottom-up)**. Sem
   `a[:,:,[0,2]] = a[:,:,[2,0]]` + `a[::-1]` o `maxdiff` é ~228 e você jura que está errado.
6. **Nunca `env.file.save()` para escrita parcial.** Abra `r+b`, `seek(abs_offset)`, `write`. Depois
   **releia** e compare com o que ia gravar.
7. **Barra de progresso é desenhada por cima do painel.** Redesenhar `Affection` ocupando a mesma
   caixa do `好感度` fez o "A" sumir atrás da barra. Meça o fim da barra na tela e a caixa segura
   no original (bbox de tinta via numpy), não a olho.
8. **Fonte grande demais "quebra" o layout**: "Dependence" a 64 px precisa de 376 px e só havia 238.
   Reduza o tamanho e ancore à direita — mas verifique o resultado na tela, não no PNG.
9. **Texto que "quebra em 3 linhas" na lista não é textura**: é comprimento de string. Antes de
   encurtar um literal da DLL, conte quantos `ldstr` apontam para ele
   (`(0x70000000|rid).to_bytes(4,"little")` no arquivo); se for 1, encurtar é seguro.
10. **Validar com o jogo aberto** é insubstituível: `Player.log` é canal de evidência (só a classe
    `log` é logada), e captura de tela com `SetCursorPos`/`mouse_event` funciona — mas janela
    **minimizada** devolve `rect=(-32000,-32000)` e a captura sai com 147 bytes.
11. **Memória**: um `.assets` por vez, nada de decodificar > 1,2 MP, pare se RSS > 1,5 GB.
12. **Queda de energia no meio**: o único jeito de saber se algo corrompeu é md5 + verify em
    processo novo. Foi assim que se provou que nada tinha sido perdido.
13. **`install_list.py --verify` agrupava por `reg[k]["arquivo"]`** → para textura *streamed* esse
    campo é `resources.assets.resS`, e carregar o `.resS` pelo UnityPy não devolve `Texture2D`
    nenhum → `KeyError: <path_id>`. Regra: para **ler a imagem** use o `.assets` (chave antes do
    `:`); para **ler o bloco cru** use `registro["arquivo"] + registro["abs_offset"]`.
14. **Textura DXT1 não é localizável por `raw.find(png)`** — o bloco comprimido não contém os
    bytes RGBA. Sintoma no `install_list --check`: `confere=false, raw_off=-1` e
    "ABORTADO: bloco original nao foi localizado". Vá para o `install_dxt1.py` (merge por bloco).
15. **`install_dxt1.py` reescreve `dxt1_offsets.json` só com o que está em `ALVOS`** → se você
    adicionar um pid sem manter os antigos, o histórico some. Sempre acrescente, nunca substitua,
    e guarde `dxt1_offsets.bak.json` antes.
16. **`glob.glob` e `cd` quebram com `[` no caminho** (`[Ryuugames]`): `glob` devolve **0** arquivos
    (silencioso!) e `Set-Location` falha. Use `os.listdir` no Python e `-LiteralPath` no PowerShell.
17. **Máscara de texto não pode ser brilho absoluto.** Texto branco sobre foto desfocada: onde o
    fundo é claro o `min(rgb) > 170` não pega nada e metade da frase fica. Use **passa-alta**
    (`|pixel - gauss(σ≈10)| > 14`), que funciona em qualquer fundo. Quando há arte colorida
    *atrás* do texto (carimbo laranja), acrescente o brilho mínimo — senão a arte é apagada junto.
18. **Cor de preenchimento chapado tem que ser amostrada por imagem** (`bg='auto'` = mediana dos
    pixels fora da máscara). A mesma "faixa clara" do tutorial é clara na página 1 e escura nas
    páginas 2 e 3; cor fixa pintou manchas de glifo.
19. **A caixa do bloco precisa conter a tinta inteira** (bbox medida, não estimada). Recortar a
    caixa 17 px acima comeu o topo dos glifos (sobra visível acima do inglês) e deixar 48 px de
    fora manteve o último caractere (`动`) vivo ao lado do texto novo.
20. **Texto com glow não se "apaga por dentro"**: o preenchimento por convolução normalizada puxa
    o anel de antialias claro em volta do glifo e o resultado é uma mancha *mais clara* no formato
    da letra. Para texto branco com halo (cards de live): apague **tudo** (glifo + halo, alpha > 2)
    e redesenhe o halo (texto em cor de glow, `GaussianBlur`, composite) + o branco por cima.
21. **`a[..., c][mascara] = matriz2D` explode** — `TypeError: NumPy boolean array indexing
    assignment requires a 0 or 1-dimensional input`. Indexe o **lado direito**:
    `a[..., c][m] = (num/den)[m]`.
22. **`maxerr` do DXT1 não é gate sozinho**: texto branco sobre fundo escuro dá `maxerr` 50–62 em
    ~1.200 px de 2,4 M (0,05%) só por quantização de bloco. O gate útil é **contagem e tamanho dos
    clusters** (maior cluster 55 px ⇒ invisível); `meanerr` fica < 0,3.
23. **Presença de shader de mosaico não é censura.** `utage-grabpass-mosaic`, `Utage/ImageEffect/Mosaic`
    e as classes `Utage.Mosaic` / `Utage.MosaicRenderer` vêm em **todo** build Utage, usadas ou não.
    Só classifique caso A com **uso** comprovado: (a) algum `MonoBehaviour` serializado contém a string
    `Mosaic` (leia `obj.get_raw_data()`, não o typetree — release build não traz typetree de
    MonoBehaviour), ou (b) a arte tem grade de bloco (razão borda/interno ≥ 2,5 em 8 e 16 px).
    Medido em *One Room*: 1.542 MonoBehaviours, **zero** hits; sprites `Body/Vagina/Clitoris/...`
    com razão 0,4–1,2 nos dois tamanhos de bloco ⇒ não censurado. O probe marca "string presente",
    então casos assim caem em `inconclusivo` e precisam dessa segunda passada.
24. **`ilspycmd` pede .NET 6 e a máquina tem 3.1 e 8**: `DOTNET_ROLL_FORWARD=LatestMajor` resolve sem
    instalar runtime. `ilspycmd -p -o <dir> <dll>` despeja o assembly em `.cs` e o `Select-String`
    responde "quem chama esta classe" em segundos (foi assim que se provou que o jogo não usa Mosaic).
25. **Não use razão de borda/interno em atlas de sprite**: áreas transparentes e chapadas dominam e a
    métrica estoura (4 a 47) sem mosaico nenhum. Rode sempre no **recorte do sprite** (`Sprite.image`)
    e confirme com dois tamanhos de bloco; para TGA solto, ignore `STAFFROLL`/`UI`/`BG` chapados.

### 7.5 Texto assado em imagem cheia: como decidir se é tela real ou mockup

Antes de gastar horas redesenhando uma tela 2048×1152, classifique com **duas** evidências:

1. **O texto existe em algum text asset?** Se a frase aparece na DLL/CSV/TextAsset, a tela é
   *mockup* (o texto real é dinâmico e já foi traduzido). Se ela **só** existe nos pixels, a
   imagem **é** o texto final e precisa ser traduzida.
2. **A tela duplica UI que já existe como peça separada?** `全体`/`設定画面` repetem exatamente o
   HUD/painel montados por texturas avulsas já traduzidas (confirme com um screenshot do jogo no
   mesmo layout) ⇒ mockup de design, não traduza.

Aplicado nesta sessão: `サムネ1/2/3` e `配信1/2/3` são tutoriais reais (frases inexistentes em
qualquer asset); `全体`, `ミニゲーム`, `設定画面`, `UI配置確認用`, `フレーム配置確認` são mockups.
Sondar "uso" por bytes de `path_id` nos `.assets` **não funciona** (todo sprite dá ~1 hit por
arquivo — ruído), e `m_Sprite` só sai lendo typetree de `MonoBehaviour`, que exige o gerador de
typetree das assemblies.

---

## 8. A forma eficiente de trabalhar (o método que funcionou)

### 8.1 Pipeline de 7 etapas

```
1. inventário      listar alvos + formato + tamanho, salvar JSON (fonte da verdade)
2. extração        canônica, com roundtrip provado (MISMATCH 0) antes de traduzir
3. tradução        em lotes, com validador automático por lote (placeholders, markup, tamanho)
4. staging         artefatos finais em pasta separada (PNG/JSONL) — nunca direto no jogo
5. validação       do staging: dimensão, canais, alpha, coerência antes/depois
6. instalação      com --dry-run | --apply | --verify | --revert, escrita in-place
7. verificação     processo novo, decodifica do disco e compara; depois conferência visual
```

### 8.2 Regras que evitaram retrabalho

- **Nada de "deve ter funcionado"**: cada etapa fecha com número (`48/48`, `0 bytes fora`, `1333/0`).
- **Byte-diff contra a cópia `.pre`** é o gate mais forte: prova que **só** as regiões previstas
  mudaram. Sem ele, um `save()` mal colocado passa despercebido.
- **Identidade de objetos** (`type`, `path_id`) antes/depois: pega repack acidental.
- **Idempotência**: o writer compara antes de escrever ("já idêntico, nada a fazer").
- **Guarda anti-re-patch**: o patcher da DLL recusa arquivo já patchado.
- **Backup em três níveis**: `.pre` (arquivo inteiro), blobs por região, md5 por região + manifesto.
- **Ordem certa para mexer em layout**: medir (numpy) → corrigir → revalidar no jogo.
- **Subagente não é evidência**: nesta sessão um subagente devolveu `partial` **sem escrever nada**
  e outros morreram por rate limit. Sempre conferir no disco (`git status`, tamanho, md5).
- **Um escritor por arquivo por vez**, e sempre com o jogo fechado (Windows trava o `.exe` e o
  arquivo aberto impede escrita).

### 8.3 Onde os gates pagaram

| Gate | Bug que ele pegou |
|---|---|
| roundtrip `MISMATCH 0` | 3 literais de display errados (`）</color>`, `【`, `】`) no patch da DLL |
| `sites_CJK_com_traducao_disponivel = 0` | 188 `log` (`Debug.Log`) que não devem ser traduzidos |
| verify pixel a pixel | label `Affection`/`Dependence` cortada pela barra |
| byte-diff vs `.pre` | garantir que nenhum byte fora das 54 regiões mudou |
| captura de tela no jogo | `VTuber Model Production` quebrando em 3 linhas |

---

## 9. Plano priorizado

| Fase | O que | Aceite | Esforço |
|---|---|---|---|
| **P0** | **Feito em 21/10** — rota A do §4 (`git stash` do diff + arquivo restaurado do HEAD) | 499 coletados, 498 passed, 1 xfailed, 40 subtests | ~10 min |
| **P1** | **Feito em 23/10** — refatoração descartada: `core.py`, `game_apply.py`, `tmp_apply.py` e `tmp_cmd_apply.txt` foram movidos para `tools/_archive/etapa3a/` (nada importava `game_apply`/`core`; evidência: `grep` sem hits fora do próprio par) | `src/tradutordgames/` sem módulo órfão; suíte segue 498 passed | ~10 min |
| **P2** | Armadilhas silenciosas 6.2: #4 WAL, #5 raiz com `reports/`, #6 `.js`, #9 TM dir, #13 `.gitignore`, #14 glossary | cada uma com teste que falharia antes | 2–3 h |
| **P3** | **README feito em 23/10** (estado real + índice de docs); falta `ROADMAP.md` (§6.4) | README executável do zero numa máquina limpa | 1 h |
| **P4** | Camada Unity de verdade: extrator por UnityPy + typetree (assets/MonoBehaviour), adapter `#US` para DLL, e pipeline de textura (staging → in-place → verify) | os 5 gates de 8.2 verdes num jogo real; `MISMATCH 0` na extração | 2–4 dias |
| **P5** | Ligar os validators por engine no pipeline (hoje só os testes os exercitam) | `validate_pair` chamado em `run_translate`, com teste | 2 h |

**P4 é o que destrava o objetivo do projeto** (varrer qualquer pasta e extrair sem agente por
jogo). P0–P3 são higiene: sem eles nada mais é confiável.

---

## 10. Artefatos da sessão Unity (agora versionados)

**Atualizado em 23/10**: o que era volátil em `%TEMP%\opencode\gtrans` foi copiado para dentro do
repo, sem os assets (a pasta original tem 4,8 GB de cópias de `.assets`; só o código e os JSON de
metadados foram trazidos).

| destino no repo | conteúdo |
|---|---|
| `tools/unity/*.py` (33) | instaladores (`install_tex`, `install_list`, `install_dxt1`, `install_tabs`, `install_dll_v2`), gates (`check_install2`, `check_tabs`, `check_tabs_area`, `install_dxt1 --verify`, `gate_v2`, `dn_gate`), builders (`texbuild`/`texspec`/`texjobs`, `cards_build`, `map_build`, `tut_build`, `hud_build`), inspeção (`cur_dump`, `dump_pid`, `cur_sheets`, `grid_crop`, `triagem_tex`, `ref_tex`, `usage_scan`, `dll_strings`, `extract_strings`) e a cadeia da DLL/`displayName` (`patch_dll_v2`, `patch_dn`, `dn_prep`, `dn_validate`, `dn_overrides`, `apply_patch`) |
| `tools/unity/_data_exemplo/` (10 JSON/PY, 250 KB) | inventário de texturas, offsets instalados (`install_registry.json`, `dxt1_offsets.json`) e formato de entrada de `patch_dll_v2`/`patch_dn` |
| `tools/unity/README.md` | como trocar os caminhos, ordem de uso, limites conhecidos |
| `docs/PLAYBOOK_TRADUCAO_UNITY.md` | o método end-to-end (5 camadas, decisão mockup, apagar/redesenhar, gates) |
| `docs/exemplo-unity/` | `ESTADO_FINAL.md` (md5, inventário, fora de escopo), `REVERT_TEX.md`, `REVERT_DLL.md` |

O `gtrans` no `%TEMP%` **continua existindo** e continua sendo a fonte dos PNGs `_before`/`_after`
(`gtrans\texstage\preview\`) e dos backups de textura (`gtrans\texbackup\`). Se o `%TEMP%` for
limpo, perdem-se os backups de região — os `.pre` dentro da pasta do jogo não foram tocados.

Esses scripts **não** foram promovidos a `src/tradutordgames/`: continuam sendo referência de
técnica. A promoção é a P4 (reescrever com teste), não um `git mv`.

