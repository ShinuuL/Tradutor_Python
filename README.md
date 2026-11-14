# TradutorDGames

Ferramenta para varrer pastas de jogos, extrair textos que ainda não estão em inglês e
traduzi-los de forma auditável: relatório por string (`.csv`/`.jsonl`/`.md`), memória de
tradução e aplicação com backup + restore.

Hoje o produto é **biblioteca + servidor MCP**. A GUI Tkinter, o `translation_reference/` e o
build PyInstaller citados em versões antigas deste README **foram removidos** (commits
`4ce75ca` e `01ea0ff`).

## Estado (12/11/2026)

```powershell
py -3.14 -m pytest -q
# 650 passed, 8 skipped, 1 xfailed, 40 subtests in ~15s
```

- Os 8 `skipped` são os testes que precisam da ROM real: sem `TRADUTORDGAMES_NDS_ROM` eles
  são pulados; com a variável definida, rodam e o total de `passed` sobe.
- O `1 xfailed` é defeito real e conhecido (`escape_xunity` não escapa `//`; o leitor do XUnity
  descarta a linha). Está como `@unittest.expectedFailure` de propósito — não é teste instável.
- Adapters para Godot, Kirikiri, NDS, Ren'Py, RPG Maker VX Ace, Tyrano e Wolf RPG (7) e
  4 validators.
- A camada Unity do pipeline é **heurística** e não cobre o que uma tradução real exige; o
  ferramental que cobre está em `tools/unity/` (ver "Onde ler").

## Instalar

```powershell
py -3.14 -m pip install -e ".[dev]"
```

O pacote vem de `src/` (editable). Não use o `.venv` do repo para rodar o projeto nem os
testes: ele não tem `pytest` nem o pacote.

## Rodar

```powershell
py -3.14 -m tradutordgames.mcp_server.server    # sempre funciona
tradutordgames-mcp                              # console script (só se %Scripts% do Python estiver no PATH)
```

Nesta máquina o `.exe` do console script existe em
`C:\Users\kinga\AppData\Local\Python\pythoncore-3.14-64\Scripts\tradutordgames-mcp.exe`, mas
essa pasta **não está no PATH** — use a forma `python -m`.

7 tools MCP: `ping`, `mcp_status`, `scan_game`, `tm_lookup`, `preview_pending`, `apply_files`,
`restore`. As duas últimas **exigem** `i_approve_write_game_files=true` e recusam antes de
qualquer escrita, por desenho.

Regras do scanner: somente leitura; nunca varre a raiz do projeto nem um ancestral dela.

## NDS — Digimon Story Sunburst (PT-BR)

A ROM original fica em `D:\Games\melonDS-1.1-windows-x86_64\Digimon Story - Sunburst (Japan) (Rev 1)\...nds`
e nunca é aberta para escrita. Trabalha-se sempre em cópia dentro de `build/`.

Variável de ambiente (ativa os testes de integração com ROM real):
```powershell
$env:TRADUTORDGAMES_NDS_ROM = "<caminho da ROM>"
```

### Extração (somente leitura)
```powershell
# MSG.PAK + relatório
py -3.14 -m tradutordgames.adapters.nds --rom "<ROM>" --out reports/nds_sunburst

# incluindo rótulos do ARM9
py -3.14 -m tradutordgames.adapters.nds --rom "<ROM>" --out reports/nds_sunburst --arm9
```

### Tradução em lote (MSG.PAK)
```powershell
# exportar strings para traduzir (grupos 39-85 por padrão)
py -3.14 -m tradutordgames.adapters.nds_translate export --rom "<ROM>" --out reports/nds_sunburst/batch.jsonl --groups 42-44

# validar o mapa contra a ROM (não escreve nada)
py -3.14 -m tradutordgames.adapters.nds_translate check --rom "<ROM>" --map translations/nds_sunburst/ptbr.jsonl --boxes

# montar a ROM traduzida (escreve em build/, nunca na ROM original)
py -3.14 -m tradutordgames.adapters.nds_translate build --rom "<ROM>" --map translations/nds_sunburst/ptbr.jsonl --out build/nds_sunburst_ptbr.nds
```

`check` acrescenta `--max-extra-lines N` para recusar textos que estourem as linhas da caixa;
`build` aceita a mesma flag (padrão `0`). Com o mapa atual, o `check` imprime
`aprovadas 7127, puladas 92, com erro 0, inexistentes 0` e sai com código `0`; o `build`
correspondente aplica as 7127 strings, grava 67.108.864 bytes e realoca `dat/MSG.PAK` e
`dat/font/font_dg.ntt`.

### Relatórios de diagnóstico (read-only na ROM)
```powershell
py -3.14 -m tradutordgames.adapters.nds_translate stats --rom "<ROM>" --map translations/nds_sunburst/ptbr.jsonl --out reports/nds_sunburst/stats.md
py -3.14 -m tradutordgames.adapters.nds_translate kanji --rom "<ROM>" --out reports/nds_sunburst/kanji.md
py -3.14 -m tradutordgames.adapters.nds_translate dupes --rom "<ROM>" --map translations/nds_sunburst/ptbr.jsonl --out reports/nds_sunburst/dupes.jsonl
py -3.14 -m tradutordgames.adapters.nds_translate placeholders --rom "<ROM>" --out reports/nds_sunburst/placeholders.csv --emit-skip reports/nds_sunburst/skip.jsonl
```

`stats` também aceita `--json` (stdout em JSON); `kanji` aceita `--groups` e `--contexts`;
`placeholders` aceita `--pattern` para um motivo extra por regex.

### Fontes com acentos PT-BR
```powershell
py -3.14 -m tradutordgames.adapters.nds_write --rom "<ROM>" --out build/teste_acentos.nds --accents --set "39:0=AÇÃO: coração, pão, você" --png build/font_acentos.png --show
```

`--set GRUPO:INDICE=TEXTO` pode repetir quantas vezes precisar; `--png` gera a folha de
conferência dos glifos e `--show` imprime os glifos em arte ASCII. A fonte editada é a
`dat/font/font00.ntt` por padrão (`--font` troca o caminho).

#### Fonte do menu (`font_dg`) também é estendida

Os menus do jogo usam a `dat/font/font_dg.ntt`, que tem só 320 códigos (`0x000`..`0x13F`)
enquanto a `font00` das mensagens tem 480. Os acentos PT-BR começam em `0x13C`, então parte
deles cairia fora da `font_dg` — e a que caísse dentro seria desenhada como **caixa branca**.
Por isso o `build` passa a fonte do menu por `extend_font(..., require_base=True)`
(`nds_write.py`):

- completa a fonte de **320 para 343 glifos** (`0x157`): 26 acentos em `0x13C`..`0x155` e o
  `!` em `0x156`;
- recusa gravar por cima de glifo real: só aceita slot que seja o preenchimento repetido da
  fonte original, e exige a letra base de cada acento na fonte;
- só entra no repack se os bytes realmente mudaram — mapa sem acento não paga a realocação.

O `build_rom` faz isso por `menu_font_path` (padrão `dat/font/font_dg.ntt`; `None` desliga).
Quando os bytes mudam, o build realoca `dat/font/font_dg.ntt` para a área livre e imprime
`fonte do menu estendida: dat/font/font_dg.ntt`. ROM de fixture, sem `font_dg`, grava só a
`font00` e avisa no stderr.

### Proposta de tradução via LLM (OpenRouter)
```powershell
$env:OPENROUTER_API_KEY = "<chave>"

# só conta as linhas status=todo, sem chamar o motor
py -3.14 -m tradutordgames.adapters.nds_llm --map reports/nds_sunburst/batch.jsonl --dry-run

# gera a proposta em reports/nds_sunburst/llm/lote_0001.jsonl
py -3.14 -m tradutordgames.adapters.nds_llm --map reports/nds_sunburst/batch.jsonl --glossary docs/glossary_sunburst.txt --rom "<ROM>"
```

`nds_llm` é só proposta: nunca escreve em `translations/nds_sunburst/ptbr.jsonl` nem na
ROM — promover para o mapa é decisão do dev. A chave vem de `OPENROUTER_API_KEY` (sem ela o
runner para com exit `2`); `OPENROUTER_MODEL` e `OPENROUTER_BASE_URL` sobrepõem o padrão
`openai/gpt-4o-mini` em `https://openrouter.ai/api/v1` (as flags `--model`/`--base-url` fazem
o mesmo na linha de comando). `--out-dir` troca o destino (padrão
`reports/nds_sunburst/llm`), `--chunk-size` as linhas por lote (padrão 5) e `--limit` corta a
quantidade de linhas.

O que sai no lote:

- **cabeçalho auditável** na primeira linha: `tipo`, `lote`, `model`, `base_url`, `gerado_em`;
- uma linha por string com `group`, `index`, `jp`, `pt`, `status` (`ok`/`review`/`skip`),
  `note` e o `usage` do lote (tokens e custo repetidos em todas as linhas — some pela
  primeira, não pelo arquivo);
- arquivo de lote **nunca é sobrescrito** (aberto em modo `"x"`): se `lote_0001.jsonl` já
  existe, o runner recusa e pede outro `--out-dir`. Destino dentro de `translations/` é
  recusado — a proteção é ancorada na raiz do projeto, não no CWD.

Validação de cada proposta: tags (`{0xXXXX}`) na mesma ordem, no máximo tantas `{BR}` quantas
o original (`alvo ≤ fonte`), charset derivado da própria fonte (`GLYPHS` + acentos + `!`, o que
o build recusaria já sai `review`) e, com `--rom`, largura em pixels via `check_translation`;
sem ROM ficam só tags, `{BR}` e charset. `--glossary` aceita pares `origem = traducao`; o
padrão é `docs/glossary_sunburst.txt` (19 pares).

#### Motor (`llm_engine`) apontado para a OpenRouter

`OpenAICompatEngine` ganhou `api_key` (vira `Authorization: Bearer ...`), `extra_headers`
(leva `HTTP-Referer`/`X-Title`) e `system_prompt` (recebe o prompt PT-BR com glossário de
`prompt.build_system_prompt`); sem `api_key` o comportamento do Ollama local não muda. O
`SYSTEM_PROMPT` continua intocado: é o contrato do MCP.

- retry de rede/timeout/5xx e dos transitórios **408/429/503**, respeitando `Retry-After`
  quando o servidor informa (teto de 30 s);
- **429 esgotado aborta o lote** e não subdivide: insistir multiplicaria chamadas contra a
  mesma cota;
- `max_tokens = 260 * nº de textos do chunk`; `finish_reason == "length"` conta como falha
  (nunca como tradução válida) e um chunk de 1 texto ganha **uma** nova tentativa com o teto
  dobrado;
- `take_usage()` devolve tokens e custo acumulados desde a chamada anterior — é o que abastece
  o `usage` do lote.

**Procedência da receita:** a ideia (endpoint OpenRouter, lote curto, `max_tokens`
proporcional, filtro de `finish_reason`) foi adaptada de `github.com/selimozten/ds-translate`,
mas **reimplementada do zero**. O repositório de lá **não tem arquivo `LICENSE`** (a API do
GitHub devolve `license: null`), apesar de o README dizer MIT — sem licença explícita, nada
de código é copiado de lá, só a receita.

### Testes
```powershell
py -3.14 -m pytest -q tests/test_adapter_nds.py tests/test_adapter_nds_write.py tests/test_nds_translate.py tests/test_nds_llm.py
```

Sem `TRADUTORDGAMES_NDS_ROM`, os casos que dependem da ROM real são pulados (`skipped`).

## Onde ler (nesta ordem)

| arquivo | para quê |
|---|---|
| `docs/PLAYBOOK_TRADUCAO_UNITY.md` | método operacional: as 5 camadas de texto de um jogo Unity, decisão "tela real × mockup", apagar/redesenhar texto assado, gates, checklist |
| `docs/CONTINUIDADE_E_ARMADILHAS.md` | estado real do repo, causa raiz das refatorações, armadilhas medidas (sintoma → causa → regra), plano P0–P5 |
| `tools/unity/README.md` | os scripts que executaram o playbook num jogo real, com ordem de uso e limites |
| `docs/exemplo-unity/` | relatório final da tradução-exemplo e os dois procedimentos de reversão |
| `docs/glossary_sunburst.txt` | glossário do Sunburst (`origem = traducao`), usado pelo prompt do `nds_llm` |
| `AGENTS.md` | regras para agentes neste repo (escopo, modo somente leitura, pesquisa) |

`ROADMAP.md` é anterior à limpeza de escopo; leia-o como histórico, não como plano vigente.
O plano vigente está no §9 do `CONTINUIDADE_E_ARMADILHAS.md`.

## Estrutura

```
TradutorDGames/
  AGENTS.md
  pyproject.toml
  src/tradutordgames/
    mcp_server/            # servidor MCP (entry point) e tools
    pipeline.py            # orquestração (prepare/translate/apply/restore)
    scanner.py             # varredura de arquivos e detecção de texto não-inglês
    appliers.py            # aplicação por formato (com backup/restore)
    coverage.py            # cobertura da varredura
    unity_extract.py       # extração Unity (heurística hoje)
    unity_merge.py         # merge de traduções Unity
    unity_verify.py        # verificação pós-merge
    llm_engine.py          # motor LLM (OpenAI-compatível: Ollama local e OpenRouter)
    prompt.py              # prompt do sistema (contrato do MCP) e prompt PT-BR com glossário
    tm_db.py tm_store.py global_tm.py   # memória de tradução
    placeholders.py name_repair.py      # preservação de markup e correção de nomes
    adapters/              # godot, kirikiri, nds, nds_llm, nds_translate, nds_write, renpy, rpgmaker_vxace, tyrano, wolfrpg
    validators/            # godot, renpy, rpgmaker, tyrano
  tests/                   # 32 arquivos, 650 testes (+ 8 pulados sem a ROM real)
  tools/unity/             # ferramental da tradução Unity real (não é pacote)
  tools/censorship/        # probe read-only de sinais de censura (probe_censorship.py)
  tools/_archive/etapa3a/  # refatoração interrompida, preservada
  docs/
    PLAYBOOK_TRADUCAO_UNITY.md CONTINUIDADE_E_ARMADILHAS.md CONVENTIONS.md cuidados_agentes.md
    glossary.txt           # UTF-16 LE com BOM (armadilha #14 do CONTINUIDADE)
    censorship/            # provas da sonda de censura
    exemplo-unity/         # relatório final da tradução-exemplo + reversões
    investigacoes/         # investigações por engine (RPG Maker VX Ace, Wolf RPG)
    referencia/            # notas de referência (principais bibliotecas C#/Unity)
  reports/                 # saídas de varredura/tradução (dados, não código)
```

## Limites conhecidos

- Sem GUI e sem `.exe`: só biblioteca + MCP.
- Textura com texto assado (Unity) não é feita pelo pipeline; é feita pelos scripts de
  `tools/unity/` com inspeção visual humana.
- `scan_game` recusa varrer a própria raiz do projeto (proteção contra auto-varredura).
- O `.gitignore` e o WAL do SQLite têm armadilhas documentadas no `CONTINUIDADE` §6.2.

## Licença

Projeto interno. Sem licença pública definida.
