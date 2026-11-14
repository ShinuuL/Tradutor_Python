# Servidor MCP — TradutorDGames (ETAPA 4: tools de emulador + validação em tela)

Servidor MCP (Model Context Protocol) via **stdio**, construído com o SDK
oficial Python (`mcp[cli]>=2.2.0,<3`).

- **ETAPA 1**: scaffold — ferramentas de saúde `ping` e `mcp_status`.
- **ETAPA 2**: 4 tools de **leitura** para o chat preparar/traduzir sem
  um modelo local (Ollama foi eliminado desta etapa). Todas embrulham
  funções existentes do pipeline via import (`tradutordgames.scanner`,
  `TMStore`/`ChainedTM`, `pipeline.classify_lowcost`,
  `placeholders.validate_pair` + validadores base) — sem copiar lógica.
  Nenhuma tool escreve em arquivos do jogo nem chama LLM. O SQLite do host
  é a única exceção de embrulho: é aberto direto em modo **somente leitura**
  (ver `tm_lookup`), porque `TranslationDB` não oferece abertura readonly.
- **ETAPA 3**: `apply_files`/`restore` com **gate explícito** (dry-run por
  padrão), resources de leitura dos artefatos gerados e o prompt
  `translate_chunk`. **PRÉ-REQUISITO**: todo `game_id`/parâmetro de URI é
  sanitizado (`re.sub(r"[^A-Za-z0-9._-]+","_", ...)` + rejeição de `..` e de
  caminhos absolutos) antes de virar caminho de arquivo.
- **ETAPA 4**: 10 tools `emu_*` para o agente **jogar o jogo no melonDS
  1.1** e validar a tradução na tela (screenshot obrigatório), mais o
  resource `emulador://regras` e o prompt `validar_tela`, que injetam
  `docs/REGRAS_AGENTE_JOGO.md` (gramática PT-BR + playbook de comandos).
  Automação 100% de biblioteca padrão (`ctypes`: `SendInput`/`BitBlt`/
  `PrintWindow`), sem fork do emulador e sem dependência nova.

## Instalação

Do jeito normal, instale o pacote (ele já declara `mcp[cli]>=2.2.0,<3`):

```
pip install -e .
```

Para instalar só o SDK, sem o pacote:

```
pip install -r src/tradutordgames/mcp_server/requirements-mcp.txt
```

O requisito mínimo é `mcp[cli]>=2.2.0,<3`. No SDK v2, o servidor é criado
com `MCPServer(PROJECT_NAME, version=SERVER_VERSION)`, e `SERVER_VERSION` é
`0.4.0`; o `initialize` expõe esse valor em `serverInfo.version`. Se o SDK v2
não estiver disponível, ou se o construtor não aceitar `version`, `server.py`
mantém o fallback para o `FastMCP` do SDK v1 (mesma API básica
`@mcp.tool()` / `mcp.run()`).

## Executar (stdio)

```
tradutordgames-mcp
```

equivalente a `python -m tradutordgames.mcp_server.server`.

`MCPServer.run()` usa transporte `stdio` por padrão — o padrão para servidores
MCP embutidos em IDEs e agentes.

## Testar com o MCP Inspector

```
mcp dev src/tradutordgames/mcp_server/server.py
```

> No Windows, se o PowerShell não reconhecer o comando `mcp`, veja a seção
> "Windows: comando `mcp` não reconhecido" mais abaixo.

## Executar via Docker (container)

A imagem (`src/tradutordgames/mcp_server/Dockerfile`) empacota o servidor MCP
com `python:3.14-slim`, instala o pacote em modo editável
(`pip install -e .`, a partir do `pyproject.toml`) e usa o mesmo pin
versionado `mcp[cli]>=2.2.0,<3`. As saídas do scan são gravadas em
`/app/reports`; monte um volume para persistir no host.

> **Por que `-e .` e não `pip install .`**: o servidor deriva `PROJECT_ROOT` de
> `Path(__file__).parents[3]`, que ancoram a trava de raiz e as saídas em
> `reports/`. Com instalação editável o código fica em
> `/app/src/tradutordgames/mcp_server/server.py` e `parents[3] == /app`; uma
> instalação não-editável moveria o arquivo para `site-packages` e a
> derivação apontaria para o lugar errado.

Build (contexto = raiz do repositório):

```
docker build -t tradutordgames-mcp -f src/tradutordgames/mcp_server/Dockerfile .
```

Run (stdio — o `-i` mantém o stdin aberto para o cliente MCP):

```
# Linux/macOS
docker run -i --rm -v "$(pwd)/reports:/app/reports" tradutordgames-mcp

# PowerShell (Windows)
docker run -i --rm -v "${PWD}/reports:/app/reports" tradutordgames-mcp
```

O servidor conversa pelo stdin/stdout do container (padrão do `mcp.run()`); os
relatórios gerados por `scan_game` (e a TM consumida por `tm_lookup`) caem em
`reports/` no host. Se `reports/` não existir no host, o Docker cria a pasta
no primeiro run.

> **Sobre o ignore de contexto**: este projeto mantém
> `src/tradutordgames/mcp_server/Dockerfile.dockerignore` listando o que deve
> ficar fora do contexto (`.venv`, `reports`, jogos de teste, VCS,
> `__pycache__`) — sem isso, `docker build ... .` (contexto = raiz do
> repositório) enviaria o repositório inteiro ao daemon. Os `COPY` são
> granulares (`pyproject.toml` e `src/`), então a imagem não carrega o resto.
>
> **Atenção**: o Docker só aplica um `.dockerignore` que esteja na **raiz do
> contexto** (ou o `<dockerfile>.dockerignore` correspondente, Docker
> 20.10+/BuildKit). O nome `Dockerfile.dockerignore` neste diretório é uma
> convenção do projeto, não um arquivo lido automaticamente pelo daemon — para
> valer de fato, copie-o para `.dockerignore` na raiz antes do build. Revisar
> na Etapa 5.

## Windows: comando `mcp` não reconhecido no PowerShell

O CLI `mcp` (Inspector/`mcp dev`) está instalado, mas o PowerShell **não o
encontra**:

- **Causa**: o pacote `mcp[cli]` instala `mcp.exe` no diretório `Scripts\` do
  Python, que **não está no PATH** do usuário. O `py -m mcp` também não
  funciona: o pacote `mcp` não expõe `__main__` (só o entry point
  `mcp.cli:app`), então `No module named mcp.__main__`.
- **Invocação funcional** (usar o caminho completo do console script — no
  host de desenvolvimento, o Python global 3.14 fica sob
  `%LOCALAPPDATA%\Python\pythoncore-3.14-64`; abaixo usamos
  `$env:LOCALAPPDATA`, o equivalente do PowerShell):

```
& "$env:LOCALAPPDATA\Python\pythoncore-3.14-64\Scripts\mcp.exe" dev src/tradutordgames/mcp_server/server.py
& "$env:LOCALAPPDATA\Python\pythoncore-3.14-64\Scripts\mcp.exe" version   # -> MCP version 2.2.0
```

> Em qualquer ambiente, o console script fica em `<python>\Scripts\mcp.exe`,
> onde `<python>` é a raiz da instalação do Python (use
> `py -c "import sys; print(sys.executable)"` para descobri-la).

Alternativas: `npx @modelcontextprotocol/inspector` (Inspector via Node,
disponível no host — independe do `mcp.exe`) ou adicionar
`...\Scripts` do Python ao PATH (por decisão do usuário; este repositório não
altera o PATH).

## Ferramentas (ETAPA 4) — emulador melonDS

Todas seguem a **regra de ouro** embutida na descrição: *nunca declare tela
validada sem screenshot em `reports/emu/`* — fonte completa em
`docs/REGRAS_AGENTE_JOGO.md` / resource `emulador://regras`.

### `emu_status() -> dict`

Janela do melonDS encontrada? (`running`, `hwnd`, `title`, `focused`),
área de render real (`layout_area`), painéis calculados (`top`/`bottom` em
pixels da janela), `layout_config` lido do `melonDS.toml`, `keymap`
(botão→VK) e caminhos do emulador. Nada é gravado.

### `emu_launch(rom, emu_exe="") -> dict`

Abre `melonDS.exe <rom>` (a ROM vai como **argumento posicional**; `-b` é
modo de firmware, não caminho). Se o emulador já está rodando devolve
`already_running=true` e **não** inicia segunda instância (janela única =
replay determinístico). Ex.: `rom: "build/nds_sunburst_ptbr.nds"`.

### `emu_focus() -> dict`

Traz a janela para frente — `SendInput` só chega com a janela em foco.
Falha com erro claro se a política do Windows bloquear (aí o dev clica
manualmente e o agente chama de novo).

### `emu_screenshot(screen="both", label="") -> dict`

Captura via `BitBlt` da client area (fallback `PrintWindow`
`PW_RENDERFULLCONTENT`), PNG codificado com `zlib` (stdlib) em
`reports/emu/<data>_<label>_<tela>.png`. `screen`: `both` | `top` |
`bottom` (recorta o painel). Devolve `panels` + `note` com o retângulo do
painel inferior para mapear cliques. **Chamar após cada ação.**

### `emu_click(x, y, hold_ms=60) -> dict`

Toque/stylus na **tela inferior do DS** — coordenadas `0..255 × 0..191`,
convertidas para o pixel da janela pelo painel calculado (o melonDS
converte mouse em stylus automaticamente). Recusa coordenada fora da tela.

### `emu_press(buttons, hold_ms=80, gap_ms=120, repeat=1) -> dict`

Botões `A B X Y L R START SELECT UP DOWN LEFT RIGHT` via `SendInput`, com
os binds do `melonDS.toml` (padrão desta máquina: A=Z, B=X, X=C, Y=Y,
L=Q, R=E, START=Enter, SELECT=Shift, setas=W/A/S/D).

### `emu_wait(ms) -> dict`

Espera fixa 0..30000 ms (~60 fps): transições 800–1500, falhas de diálogo
400–700, logo/boot 2000–4000.

### `emu_play(steps) -> dict`

Roda uma **sequência** (lista ou JSON array) com menos idas ao LLM:
`wait`, `press`, `click`, `screenshot`, `save_state`, `load_state`.
Máx. 100 passos / 300 s por chamada; devolve `results` (log de replay) e
`screenshots` (caminhos). Ex.:

```json
[{"op": "wait", "ms": 1500},
 {"op": "screenshot", "label": "titulo"},
 {"op": "press", "buttons": ["A"]},
 {"op": "wait", "ms": 900},
 {"op": "click", "x": 128, "y": 96},
 {"op": "screenshot", "label": "dialogo"}]
```

### `emu_state_save(slot)` / `emu_state_load(slot)`

Savestates `Shift+F1..F8` / `F1..F8` (slot 1..8) — checkpoints de replay
determinístico: mesma cena + mesma sequência = mesmo cenário de bug.

### Resource `emulador://regras` e prompt `validar_tela(contexto)`

- resource: devolve o texto integral de `docs/REGRAS_AGENTE_JOGO.md`
  (regras de tradução/gramática PT-BR, checklist de bugs de tela,
  playbook de comandos, temporizações).
- prompt `validar_tela`: 2 mensagens — regras completas + o contexto do
  dev (ex. `"grupo 42-44, menu e diálogo"`) com o fluxo
  `emu_status → emu_focus → emu_play → emu_screenshot → relatório`.

### Pré-requisitos e determinismo (ETAPA 4)

- Windows + melonDS 1.1 com `DirectBoot = true` (não precisa BIOS) e
  `PauseLostFocus = false` (já são os valores atuais do toml).
- O mapeamento de painéis espelha o `ScreenLayout.cpp` do melonDS 1.1 e
  usa a **área do widget filho** (a menu bar do Qt desloca o layout ~25 px
  para baixo — medido na janela real: painéis em y=157, não 144).
- Renderer software (`[Screen] UseGL = false`) → `BitBlt` captura sem
  sair preto; com OpenGL o fallback `PrintWindow` entra automaticamente.
- Screenshots e artefatos ficam só em `reports/emu/` — nenhuma tool
  escreve no jogo ou no `ptbr.jsonl` (escrita continua gated na ETAPA 3).

## Ferramentas (ETAPA 3)

### `apply_files(translated_dir, game_root, i_approve_write_game_files=False) -> dict`

Aplica traduções sobre o jogo **somente com autorização explícita**. Embrulha
`translate_game_text.cmd_apply` e importa/referencia
`appliers.apply_to_copy` (o motor de cópias do pipeline).

- **Dry-run por padrão**: sem `i_approve_write_game_files=true` a tool
  **RECUSA** (espelha o exit 3 do `cmd_apply`) e **nada** é gravado.
- Com a flag, gera backup `.bak` byte-idêntico ao original e
  `applied_manifest.json` em `translated_dir` **antes** da primeira escrita
  no jogo; reaplicação é idempotente (hash atual deve conferir com
  `sha256_before`; arquivo modificado externamente é abortado sem escrita).
- **Trava de raiz**: `game_root` nunca pode ser a raiz do projeto;
  `translated_dir` não pode ser igual a `game_root`, estar dentro dele nem
  contê-lo. Pastas independentes de cópia sob `tests/` continuam permitidas.
- O stdout do comando é capturado (proteção do transporte stdio) e devolvido
  em `output`.

Exemplo:
```json
{
  "translated_dir": "D:/Jogos/Exemplo/traduzido",
  "game_root": "D:/Jogos/Exemplo",
  "i_approve_write_game_files": true
}
```
→ `{exit_code: 0, counts: {applied, reusedBackups, protected, missingOriginal,
failures}, artifacts: [{kind: "appliedManifest", path}], manifest, output}`

> Sem a flag, a tool responde com erro (nada é gravado) — idêntico ao
> comportamento do CLI sem `--i-approve-write-game-files`.

### `restore(manifest, i_approve_write_game_files=False) -> dict`

Restaura os backups `.bak` a partir do `applied_manifest.json`. Embrulha
`translate_game_text.cmd_restore`: valida **todos** os backups em memória
(sha256 confere com `sha256_before` registrado) antes da primeira escrita e
registra o hash após a restauração por arquivo (`restored`). O `.bak` é
preservado.

- **Gate simétrico**: sem `i_approve_write_game_files=true` a tool **RECUSA** e
  **nada** é gravado, como em `apply_files` (dry-run).
- Com a flag, executa a restauração dos backups preservados.

Exemplo:
```json
{
  "manifest": "D:/Jogos/Exemplo/traduzido/applied_manifest.json",
  "i_approve_write_game_files": true
}
```
→ `{exit_code, counts: {restored, failures}, artifacts, output, restored:
[{file, sha256_after, ok}]}`

## Resources (ETAPA 3)

Leitura dos artefatos já gerados (nunca escrevem; o parâmetro `{jogo}` é
sanitizado antes de virar caminho):

- `scan://<jogo>/report` — `reports/mcp_scan/<jogo>/scan.jsonl` gerado por
  `scan_game`.
- `tm://global` — cache global (`reports/tm/global.jsonl`).
- `tm://<jogo>` — TM por-jogo (`reports/tm/<jogo>.jsonl`).

## Prompt (ETAPA 3)

### `translate_chunk(texts, game_id="")`

Prompt para o chat traduzir um **chunk** do scan **sem chamar LLM**: a
mensagem 0 embute o `SYSTEM_PROMPT` atual do motor (preservar placeholders,
markup e tags: `{}`, `%s`, `\n`, `[tags]`, `<tags>`, `\N`; nunca embrulhar
nomes próprios em colchetes) e a mensagem 1 lista os textos numerados com o
id do jogo. `texts` aceita um JSON array de strings ou linhas separadas por
quebra (uma por item).

Exemplo:
```json
{"texts": "[\"こんにちは\", \"レベル 5 {name}\"]", "game_id": "RJ01696894"}
```

## Ferramentas (ETAPA 2)

### `scan_game(root, include_ext="", batch_size=500) -> dict`

Varre uma pasta de jogo em modo **somente leitura** e gera o trio auditável:

```
reports/mcp_scan/<jogo>/scan.csv
reports/mcp_scan/<jogo>/scan.jsonl
reports/mcp_scan/<jogo>/scan.summary.md
```

- Embrulha `extract_non_english_text.iter_files` / `scan_file`.
- **Nunca altera arquivos do jogo**; as saídas sempre caem em `reports/`
  dentro da raiz do projeto (jamais na árvore varrida).
- `include_ext`: extensões extras separadas por vírgula/espaço (ex.: `"js, .dat"`).
  O conjunto padrão (json, txt, rpy, ks, csv, yaml, xml, ini, lua, po,
  strings, ts, asset, yml) é sempre varrido.
- `batch_size`: linhas por lote do agente (coluna `batch`).

Exemplo:
```json
{
  "root": "D:/Jogos/Exemplo",
  "include_ext": "",
  "batch_size": 500
}
```
→ `{csv, jsonl, summary_md, counts: {entries, raw_entries, files_scanned, batches, plugin_js_ignored}}`

### `tm_lookup(texts, game_id="") -> dict`

Consulta a memória de tradução **sem chamar LLM**. Embrulha
`TMStore`/`ChainedTM`; o SQLite do host é aberto direto em **somente
leitura** (URI `file:...?mode=ro&immutable=1` — espelhando o contrato de
`TranslationDB.lookup` por hash, mas sem criar `-wal`/`-shm`, sem seed e
sem DDL; `TranslationDB` foi evitado porque abrir o arquivo sempre escreve).
Cadeia na ordem do pipeline:
SQLite do host (se existir em `reports/tm/*.sqlite`), cache global
(`reports/tm/global.jsonl`) e TM por-jogo (`reports/tm/<game_id>.jsonl`).

> Nota: como usa `immutable=1`, um `-wal` com dados ainda não
> checkpointados não é lido — as TMs do pipeline são fechadas com
> checkpoint automático na última conexão, então o arquivo principal
> costuma estar completo. Nenhum arquivo é criado ou modificado.

Exemplo:
```json
{
  "texts": ["こんにちは、世界！", "texto sem tradução"],
  "game_id": "RJ01696894"
}
```
→ `{hits: [{source, target, origem}]}` — origem é `db`, `global` ou `jogo:<id>`.

### `preview_pending(scan, threshold=3) -> dict`

Prévia do que o chat precisará traduzir, **sem tokens e sem LLM**. Embrulha
`translate_game_text.classify_lowcost` (modo low-cost) sobre um JSONL de scan
produzido por `scan_game`. Nenhum arquivo é gravado.

- `pendencias`: textos a traduzir (item_id, file, line, text, reasons, batch).
- `lotes`: agrupamento das pendências por `batch` (o que o chat traduz por vez).
- `low_cost_report`: contagens (total, pendências, tm_hits, skip).

Exemplo:
```json
{
  "scan": "reports/mcp_scan/Exemplo/scan.jsonl",
  "threshold": 3
}
```

### `validate_pair(source, translated, engine="") -> dict`

Valida um par origem/tradução preservando placeholders e markup. Embrulha
`placeholders.validate_pair` + validadores base (tradução vazia, encoding,
quebras de linha, razão de tamanho). Não reescreve nada; `engine` fica
reservado para validadores por adapter em etapas futuras.

Exemplo:
```json
{
  "source": "こんにちは、{name}さん[p]\n",
  "translated": "Hello, {name}[p]\n"
}
```
→ `{ok: true, errors: [], warnings: []}` — se `{name}` faltar, `ok: false`.

## Ferramentas (ETAPA 1)

- `ping` — health check, retorna `"pong"`.
- `mcp_status` — retorna projeto, versão do servidor, versão do SDK MCP e
  estado dos módulos internos (`tdg_modules`).

## Testes

```
pytest tests/test_mcp_server.py tests/test_mcp_etapa2.py tests/test_mcp_etapa3.py tests/test_mcp_etapa4.py
```

Os testes usam o `Client(mcp)` **in-memory** (sem subprocesso nem porta),
padrão da documentação oficial:
https://py.sdk.modelcontextprotocol.io/v2/get-started/testing

Cobertura da ETAPA 2 (`test_mcp_etapa2.py`):
- `scan_game` só leitura: hash dos arquivos do jogo antes/depois idênticos e
  trio de saída fora da árvore do jogo; `include_ext`; rejeição de traversal
  e de saída dentro da árvore varrida.
- `tm_lookup` com hit na TM (sem LLM) e origem correta — incluindo o ramo
  SQLite: `tm_lookup` sobre um `*.sqlite` existente comprova, por mtime/hash
  antes/depois, que nenhum arquivo é criado ou modificado (origem `db`).
- `preview_pending` classificando pendências/lotes sem LLM.
- `validate_pair` bloqueando placeholder quebrado e tradução vazia.

Cobertura da ETAPA 3 (`test_mcp_etapa3.py`):
- `initialize` expõe `serverInfo.version == "0.4.0"`.
- `_sanitize_game_id`: ids seguros preservados; traversal (`..`) e caminhos
  absolutos rejeitados — no helper e via tool (`tm_lookup` com game_id
  malicioso => erro); game_id com espaços alcança a TM sanitizada.
- `apply_files` sem a flag: recusa e nada é gravado (hashes inalterados, sem
  `.bak` e sem manifesto). Com a flag: exit 0, `counts.applied == 1`, `.bak`
  byte-idêntico e manifesto com `sha256_before`; `restore` sem a flag também
  recusa sem alterar jogo/manifesto e, com a flag, devolve o jogo
  byte-idêntico ao original (1/1, `.bak` preservado). Trava de raiz/continência:
  `game_root == PROJECT_ROOT`, `translated_dir == game_root`,
  `translated_dir` dentro de `game_root` e `game_root` dentro de
  `translated_dir` bloqueados; cópias independentes em `tests/` são permitidas.
- resources: `scan://<jogo>/report`, `tm://global`, `tm://<jogo>` legíveis;
  templates/recursos expostos.
- `translate_chunk`: mensagens com SYSTEM_PROMPT + anti-colchetes e
  preservação de `{}`, `%s`, tags; textos numerados na mesma ordem.

Cobertura da ETAPA 4 (`test_mcp_etapa4.py`):
- geometria: `compute_panels` horizontal com `origin=(0,25)` reproduz os
  painéis reais (0,157,960,720)/(960,157,960,720, escala 3.75); Natural
  empilha; `swap` troca; Hybrid/rotação/sizing ≠ Even lançam `ValueError`.
- `touch_to_client`: centro do pixel DS → janela; `x=256`/`y=192` recusados.
- `encode_png`/`crop_rgba`: assinatura + IHDR corretos, IDAT infla para
  `h*(1+4w)` com filtro 0; recorte fora dos limites recusado.
- toml: `load_layout_config`/`load_keymap` de arquivos temporários; keymap
  parcial mescla com o fallback; arquivo ausente cai nos defaults.
- tools em memória (`Client(mcp)` com backend Win32 stubado):
  `emu_status` monta `layout_area`/painéis/keymap; `emu_screenshot` grava
  PNG **só** em `reports/emu/`; `emu_press` envia os VKs do keymap;
  `emu_click` recusa coordenada fora da tela e converte para o painel;
  `emu_play` respeita a ordem dos passos e recusa `op` desconhecida;
  `emu_state_*` valida slot 1..8 (Shift+F1..F8); `emu_launch` devolve
  `already_running` sem segunda instância e recusa sem ROM; `emu_wait`
  valida 0..30000 ms.
- resource `emulador://regras` devolve o doc completo e o prompt
  `validar_tela` monta 2 mensagens (regras + contexto do dev).
- as 10 tools `emu_*` têm descrição com a **regra do screenshot**.
