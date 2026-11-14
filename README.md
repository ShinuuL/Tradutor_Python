# TradutorDGames

Ferramenta para varrer pastas de jogos, extrair textos que ainda não estão em inglês e
traduzi-los de forma auditável: relatório por string (`.csv`/`.jsonl`/`.md`), memória de
tradução e aplicação com backup + restore.

Hoje o produto é **biblioteca + servidor MCP**. A GUI Tkinter, o `translation_reference/` e o
build PyInstaller citados em versões antigas deste README **foram removidos** (commits
`4ce75ca` e `01ea0ff`).

## Estado (23/10/2026)

```powershell
py -3.14 -m pytest -q
# 498 passed, 1 xfailed, 40 subtests in ~10s
```

- O `1 xfailed` é defeito real e conhecido (`escape_xunity` não escapa `//`; o leitor do XUnity
  descarta a linha). Está como `@unittest.expectedFailure` de propósito — não é teste instável.
- Adapters para Godot, Kirikiri, Ren'Py, RPG Maker VX Ace, Tyrano e Wolf RPG (6) e 4 validators.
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

## Onde ler (nesta ordem)

| arquivo | para quê |
|---|---|
| `docs/PLAYBOOK_TRADUCAO_UNITY.md` | método operacional: as 5 camadas de texto de um jogo Unity, decisão "tela real × mockup", apagar/redesenhar texto assado, gates, checklist |
| `docs/CONTINUIDADE_E_ARMADILHAS.md` | estado real do repo, causa raiz das refatorações, armadilhas medidas (sintoma → causa → regra), plano P0–P5 |
| `tools/unity/README.md` | os scripts que executaram o playbook num jogo real, com ordem de uso e limites |
| `docs/exemplo-unity/` | relatório final da tradução-exemplo e os dois procedimentos de reversão |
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
    llm_engine.py          # motor LLM (OpenAI-compatível / Ollama)
    tm_db.py tm_store.py global_tm.py   # memória de tradução
    placeholders.py name_repair.py      # preservação de markup e correção de nomes
    adapters/              # godot, kirikiri, renpy, rpgmaker_vxace, tyrano, wolfrpg
    validators/            # godot, renpy, rpgmaker, tyrano
  tests/                   # 28 arquivos, 499 testes coletados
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
