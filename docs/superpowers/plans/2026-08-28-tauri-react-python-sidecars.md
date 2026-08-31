# Tauri React Desktop Migration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Entregar a interface completa do TradutorDGames em Tauri 2, React e TypeScript para Windows 11 x64, preservando os workers Python e a aplicação Tkinter como fallback.

**Architecture:** React apresenta o fluxo Fluent Night e chama apenas comandos IPC tipados. Rust valida caminhos, supervisiona jobs e inicia dois sidecars PyInstaller; Python continua responsável por scanner, tradução, memórias, relatórios, apply e restore.

**Tech Stack:** Python 3.14+, PyInstaller, Rust stable, Tauri 2, React, TypeScript, Vite, TanStack Table, Radix Tooltip/Dialog, Vitest, Testing Library, Cargo test e NSIS.

**Spec:** `docs/superpowers/specs/2026-08-28-tauri-react-python-sidecars-design.md`

## Acompanhamento de execução — atualizado em 2026-08-31

| Task | Estado | Evidência / próximo passo |
|---|---|---|
| 1. JSONL Python | Concluída e revisada | `1bfc54a`; protocolo versionado, todos os modos e contratos de teste. |
| 2. Sidecars PyInstaller | Concluída e revisada | `b2be98e`; Windows x64/PE validado, UTF-8 e smoke dos executáveis. |
| 3. Scaffold Tauri/React | Concluída e revisada | `93f0140`; CSP/IPC restrita, sem shell na WebView; teste, lint, build e Cargo test aprovados. |
| 4. Contratos Rust/paths/parser | Concluída e revisada | `19c7bf9`; 14 testes e Clippy estrito aprovados. |
| 5. Builders e supervisor | Concluída e revisada | `39e700e`; sidecars sem shell, `jobId`, artefatos validados, streaming e cancelamento seguro. |
| 6. Relatórios e confirmação | Concluída e revisada | `5bb7de3`; manifesto SHA-256 selado, revalidação pré-spawn e executor aplica apenas bytes verificados. |
| 6A. Endurecimento da Fase 7 | Especificada, não implementada | `9c30222`; integrar adapters/TranslationDB/validadores ao pipeline antes de declarar a Fase 7 entregue. |
| 7. Estado React e IPC | Concluída e validada | `52b96b2`, `b7dc74b`; contratos tipados, reducer, contexto e hook; 11 testes, build e lint aprovados. |
| 8–12 | Especificadas, pendentes | Specs independentes de 2026-08-31; executar sequencialmente com revisão por tarefa. |

### Especificacoes independentes para as Tasks 8–12

- `docs/superpowers/specs/2026-08-31-task-8-fluent-night-shell-design.md`
- `docs/superpowers/specs/2026-08-31-task-9-prepare-translate-design.md`
- `docs/superpowers/specs/2026-08-31-task-10-review-apply-design.md`
- `docs/superpowers/specs/2026-08-31-task-11-integration-persistence-design.md`
- `docs/superpowers/specs/2026-08-31-task-12-windows-nsis-release-design.md`

### Critérios obrigatórios de entrega do roadmap

- **Fase 2:** manter os seis adapters atuais e não alegar suporte Unity antes da Fase 6 aprovada.
- **Fase 7:** expor todos os adapters, TM por jogo/global, `no-tokens` e `low-cost` na UI e nos comandos Tauri.
- **Fase 8:** concluir cache global, persistência/histórico, filtros, prévia/retry, progresso/ETA e acessibilidade antes do build NSIS final.

### Lacunas auditadas da Fase 7 (não podem ser omitidas)

- Conectar detecção/seleção de adapters ao pipeline CLI; não manter `detect_engine` e `filter_by_engine` como código sem consumidor.
- Integrar `TranslationDB` à cadeia de TM, incluindo os modos `no-tokens` e `low-cost`, mantendo compatibilidade JSONL auditável.
- Ligar validadores ao apply/patch e cobrir Kirikiri e Wolf antes de declarar validação por engine completa.
- Expôr adapters, TM global/por jogo, `no-tokens` e `low-cost` na UI das Tasks 7–10 e provar o fluxo completo na Task 11.

## Global Constraints

- Suporte oficial inicial restrito a Windows 11 x64.
- Preservar os argumentos, códigos e formatos padrão dos CLIs existentes.
- Manter `translation_reference/app/text_scanner_app.py` funcional como fallback.
- Não remover `run_scanner_app.bat` antes da aprovação final específica do desenvolvedor.
- Não alterar adapters, validators ou o motor de tradução sem uma necessidade coberta por teste e pela especificação.
- Scanner somente leitura; nenhum teste pode escrever em jogo real.
- Apply mantém confirmação dupla, flag explícita, backup, manifesto e SHA-256.
- Frontend não recebe shell genérico nem envia vetores de argumentos.
- Configurações, logs e memórias ficam em `%LOCALAPPDATA%\TradutorDGames`.
- Projetos e relatórios ficam por padrão em `%USERPROFILE%\Documents\TradutorDGames`.
- Usar eventos JSONL opcionais; a saída humana padrão continua compatível.
- Instalar por NSIS x64 no modo de usuário atual.
- Implementação de comportamento segue RED → GREEN → REFACTOR.
- Configuração e scaffolding são validados por testes de contrato ou comandos de build que falham antes de serem satisfeitos.

---

## File Structure

### Python

- `translation_reference/scripts/cli_events.py`: serialização única de eventos JSONL versionados.
- `translation_reference/scripts/extract_non_english_text.py`: flag opcional e eventos do scanner.
- `translation_reference/scripts/translate_game_text.py`: flag opcional e eventos de todos os modos.
- `translation_reference/tests/test_cli_events.py`: contrato do emissor e compatibilidade do stdout.
- `translation_reference/tests/test_cli_event_integration.py`: eventos reais dos entrypoints e semântica de saída.
- `translation_reference/build/build_tauri_sidecars.py`: build reproduzível e cópia com target triple.
- `translation_reference/build/tauri/extract_sidecar.spec`: sidecar onefile do scanner.
- `translation_reference/build/tauri/translate_sidecar.spec`: sidecar onefile do tradutor.
- `translation_reference/tests/test_build_tauri_sidecars.py`: contrato do pipeline de sidecars.

### React

- `desktop/package.json`, `vite.config.ts`, `tsconfig*.json`: toolchain e scripts.
- `desktop/src/main.tsx`, `App.tsx`: entrada e composição do shell.
- `desktop/src/domain/contracts.ts`: DTOs e união `JobEvent`.
- `desktop/src/state/workflow.tsx`: reducer e contexto do fluxo.
- `desktop/src/ipc/client.ts`: único adaptador para `invoke` e Channels.
- `desktop/src/components/`: shell, navegação, banners, tooltip, diálogo, progresso e log.
- `desktop/src/features/prepare/PrepareStage.tsx`: scanner.
- `desktop/src/features/translate/TranslateStage.tsx`: completa, no-tokens e low-cost.
- `desktop/src/features/review/ReviewStage.tsx`: tabela e retry.
- `desktop/src/features/apply/ApplyStage.tsx`: apply e restore.
- `desktop/src/styles/`: tokens Fluent Night, layout, componentes e motion.
- `desktop/src/test/`: setup, fixtures IPC e testes de acessibilidade funcional.

### Rust/Tauri

- `desktop/src-tauri/Cargo.toml`, `build.rs`, `tauri.conf.json`: app e bundle.
- `desktop/src-tauri/capabilities/default.json`: capabilities mínimas.
- `desktop/src-tauri/src/main.rs`, `lib.rs`: bootstrap e registro de comandos.
- `desktop/src-tauri/src/contracts.rs`: requests, responses e eventos serializáveis.
- `desktop/src-tauri/src/paths.rs`: diretórios persistentes e validação.
- `desktop/src-tauri/src/events.rs`: parser JSONL e fallback textual.
- `desktop/src-tauri/src/commands/args.rs`: builders de argumentos por operação.
- `desktop/src-tauri/src/jobs/`: supervisor, runner real e abstração testável.
- `desktop/src-tauri/src/reports.rs`: leitura paginada e artefatos autorizados.
- `desktop/src-tauri/src/commands/mod.rs`: comandos Tauri específicos.
- `desktop/src-tauri/tests/`: contratos de IPC, argumentos, paths e jobs falsos.

### Docs

- `README.md`: execução Tkinter e Tauri, desenvolvimento e build.
- `translation_reference/build/README_BUILD.md`: sidecars e pré-requisitos.
- `ROADMAP.md`: estado final baseado em resultados medidos.

---

### Task 1: Baseline e emissor JSONL versionado

**Files:**
- Create: `translation_reference/scripts/cli_events.py`
- Create: `translation_reference/tests/test_cli_events.py`
- Modify: `translation_reference/scripts/extract_non_english_text.py`
- Modify: `translation_reference/scripts/translate_game_text.py`

**Interfaces:**
- Produces: `CliEventWriter(enabled: bool, stream: TextIO)` com `emit(event: str, **payload) -> None`.
- Produces: opção `--events-jsonl` aceita pelo scanner e por todos os modos do tradutor.
- Produces: JSON por linha com `schemaVersion: 1` e `event`.
- Preserves: stdout humano quando a opção não é fornecida.

- [ ] **Step 1: Executar e registrar a suíte Python de baseline**

Run: `py -3.14 -m pytest translation_reference/tests -q`

Expected: suíte existente termina com código 0. Se Python 3.14 não estiver instalado, instalar o runtime autorizado antes de continuar e repetir este comando.

- [ ] **Step 2: Escrever testes falhos do emissor**

Cobrir serialização compacta UTF-8, `schemaVersion`, desativação sem saída e rejeição de payload que tente sobrescrever campos reservados:

```python
def test_emit_writes_one_versioned_json_object():
    output = io.StringIO()
    CliEventWriter(True, output).emit("progress", completed=2, total=5)
    assert json.loads(output.getvalue()) == {
        "schemaVersion": 1,
        "event": "progress",
        "completed": 2,
        "total": 5,
    }
```

- [ ] **Step 3: Verificar RED**

Run: `py -3.14 -m pytest translation_reference/tests/test_cli_events.py -q`

Expected: FAIL por ausência de `cli_events.CliEventWriter`.

- [ ] **Step 4: Implementar o emissor mínimo**

Usar apenas `json`, `sys` e tipos da biblioteca padrão. Gravar exatamente um objeto por linha e fazer `flush()`.

- [ ] **Step 5: Adicionar testes falhos das flags e da compatibilidade**

Invocar `main()` com e sem `--events-jsonl`. Sem a flag, nenhuma linha JSON deve aparecer. Com a flag, scanner e cada subcomando devem emitir pelo menos `summary` ou `error`, preservando seus códigos de saída documentados.

- [ ] **Step 6: Verificar RED das integrações**

Run: `py -3.14 -m pytest translation_reference/tests/test_cli_events.py -q`

Expected: FAIL porque os parsers ainda rejeitam `--events-jsonl`.

- [ ] **Step 7: Integrar o emissor nos CLIs**

Adicionar helper compartilhado para registrar a flag nos parsers. Emitir:

```json
{"schemaVersion":1,"event":"progress","completed":0,"total":10}
{"schemaVersion":1,"event":"artifact","kind":"scanJsonl","path":"..."}
{"schemaVersion":1,"event":"summary","outcome":"succeeded","counts":{}}
```

O texto atual continua sendo impresso. O modo no-tokens com pendências continua retornando `1`.

- [ ] **Step 8: Verificar GREEN e regressão**

Run: `py -3.14 -m pytest translation_reference/tests/test_cli_events.py translation_reference/tests/test_translate_cli.py translation_reference/tests/test_no_tokens_lowcost.py -q`

Expected: PASS.

- [ ] **Step 9: Executar formatter e suíte Python**

Run: `py -3.14 -m pytest translation_reference/tests -q`

Expected: PASS sem regressões.

- [ ] **Step 10: Commit**

```bash
git add translation_reference/scripts/cli_events.py translation_reference/scripts/extract_non_english_text.py translation_reference/scripts/translate_game_text.py translation_reference/tests/test_cli_events.py
git commit -m "feat: emitir eventos JSONL opcionais nos workers"
```

---

### Task 2: Pipeline PyInstaller para sidecars Tauri

**Files:**
- Create: `translation_reference/build/build_tauri_sidecars.py`
- Create: `translation_reference/build/tauri/extract_sidecar.spec`
- Create: `translation_reference/build/tauri/translate_sidecar.spec`
- Create: `translation_reference/tests/test_build_tauri_sidecars.py`
- Modify: `.gitignore`

**Interfaces:**
- Produces: `python translation_reference/build/build_tauri_sidecars.py --target all --target-triple x86_64-pc-windows-msvc`.
- Produces: `desktop/src-tauri/binaries/extract_non_english_text-x86_64-pc-windows-msvc.exe`.
- Produces: `desktop/src-tauri/binaries/translate_game_text-x86_64-pc-windows-msvc.exe`.

- [ ] **Step 1: Escrever testes falhos do pipeline**

Testar resolução do target triple, nomes de destino, recusa de target desconhecido e comandos PyInstaller formados sem shell:

```python
def test_sidecar_name_contains_windows_target_triple():
    assert sidecar_filename("translate_game_text", "x86_64-pc-windows-msvc") == (
        "translate_game_text-x86_64-pc-windows-msvc.exe"
    )
```

- [ ] **Step 2: Verificar RED**

Run: `py -3.14 -m pytest translation_reference/tests/test_build_tauri_sidecars.py -q`

Expected: FAIL por ausência do módulo.

- [ ] **Step 3: Implementar o build mínimo e as specs**

As specs usam `onefile`, preservam stdout/stderr capturáveis e incluem `scripts/lib`. O script chama `sys.executable -m PyInstaller`, verifica os dois executáveis e copia cada resultado para `desktop/src-tauri/binaries` com o target triple.

- [ ] **Step 4: Ignorar somente artefatos gerados**

Adicionar `desktop/src-tauri/binaries/*.exe`, `desktop/dist/`, `desktop/node_modules/` e `desktop/src-tauri/target/` ao `.gitignore`. Como o repositório ignora `*.spec` globalmente, acrescentar `!translation_reference/build/tauri/*.spec` depois dessa regra para versionar somente as duas specs-fonte desta integração.

- [ ] **Step 5: Verificar GREEN**

Run: `py -3.14 -m pytest translation_reference/tests/test_build_tauri_sidecars.py -q`

Expected: PASS.

- [ ] **Step 6: Construir e testar os sidecars**

Run: `py -3.14 translation_reference/build/build_tauri_sidecars.py --target all --target-triple x86_64-pc-windows-msvc`

Run: `desktop\src-tauri\binaries\extract_non_english_text-x86_64-pc-windows-msvc.exe --help`

Run: `desktop\src-tauri\binaries\translate_game_text-x86_64-pc-windows-msvc.exe --help`

Expected: três comandos com código 0 e sem janela de console persistente.

- [ ] **Step 7: Commit**

```bash
git add .gitignore translation_reference/build/build_tauri_sidecars.py translation_reference/build/tauri translation_reference/tests/test_build_tauri_sidecars.py
git commit -m "build: gerar sidecars Python para Tauri"
```

---

### Task 3: Scaffold verificável do Tauri e React

**Files:**
- Create: `desktop/package.json`
- Create: `desktop/package-lock.json`
- Create: `desktop/index.html`
- Create: `desktop/vite.config.ts`
- Create: `desktop/eslint.config.js`
- Create: `desktop/tsconfig.json`
- Create: `desktop/tsconfig.app.json`
- Create: `desktop/tsconfig.node.json`
- Create: `desktop/src/main.tsx`
- Create: `desktop/src/App.tsx`
- Create: `desktop/src/vite-env.d.ts`
- Create: `desktop/app-icon.svg`
- Create: `desktop/src/test/setup.ts`
- Create: `desktop/src/App.test.tsx`
- Create: `desktop/src-tauri/Cargo.toml`
- Create: `desktop/src-tauri/build.rs`
- Create: `desktop/src-tauri/tauri.conf.json`
- Create: `desktop/src-tauri/capabilities/default.json`
- Create: `desktop/src-tauri/src/main.rs`
- Create: `desktop/src-tauri/src/lib.rs`

**Interfaces:**
- Produces: scripts `dev`, `build`, `test`, `lint`, `tauri`.
- Produces: app Tauri `TradutorDGames` com bundle NSIS `currentUser`.
- Consumes: os dois `externalBin` gerados na Task 2.

- [ ] **Step 1: Criar teste de shell mínimo antes da UI**

```tsx
test("renders the four-stage application landmark", () => {
  render(<App />);
  expect(screen.getByRole("main")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Preparar" })).toBeInTheDocument();
});
```

- [ ] **Step 2: Instalar dependências e verificar RED**

Instalar React, Tauri, TypeScript, Vite, Vitest, Testing Library, TanStack Table, Radix Tooltip/Dialog e ESLint. Versionar o lockfile.

Run: `npm.cmd --prefix desktop test -- --run`

Expected: FAIL porque `App` ainda não fornece o landmark e heading.

- [ ] **Step 3: Criar o shell mínimo e configuração Tauri**

Registrar somente capabilities padrão necessárias, dialog e opener restritos. Configurar `externalBin`, target NSIS, `installMode: currentUser`, janela mínima e identificador estável. Criar um SVG próprio com o monograma técnico `TDG` e gerar os ícones Windows pelo comando `npm.cmd --prefix desktop run tauri icon app-icon.svg`; não reutilizar assets de jogos.

- [ ] **Step 4: Verificar frontend GREEN**

Run: `npm.cmd --prefix desktop test -- --run`

Expected: PASS.

- [ ] **Step 5: Verificar compilações do scaffold**

Run: `npm.cmd --prefix desktop run build`

Run: `cargo test --manifest-path desktop/src-tauri/Cargo.toml`

Expected: ambos com código 0.

- [ ] **Step 6: Commit**

```bash
git add desktop
git commit -m "feat: criar shell Tauri e React"
```

---

### Task 4: Contratos, paths e parser de eventos Rust

**Files:**
- Create: `desktop/src-tauri/src/contracts.rs`
- Create: `desktop/src-tauri/src/paths.rs`
- Create: `desktop/src-tauri/src/events.rs`
- Modify: `desktop/src-tauri/src/lib.rs`

**Interfaces:**
- Produces: `Operation`, `JobOutcome`, `JobEvent`, requests e responses com `serde` camelCase.
- Produces: `AppPaths::resolve(app_handle) -> Result<AppPaths, AppError>`.
- Produces: `parse_worker_line(line: &str) -> ParsedWorkerLine`.

- [ ] **Step 1: Escrever testes falhos dos contratos**

Cobrir serialização camelCase, rejeição de valores fora dos limites e ausência de campo de argumentos livres.

- [ ] **Step 2: Escrever testes falhos de paths**

Cobrir arquivo versus diretório, extensão JSONL, caminho Unicode, projeto fora da pasta de instalação e escopo de artefato conhecido.

- [ ] **Step 3: Escrever testes falhos do parser**

```rust
#[test]
fn parses_versioned_progress_event() {
    let parsed = parse_worker_line(
        r#"{"schemaVersion":1,"event":"progress","completed":4,"total":10}"#,
    );
    assert_eq!(parsed, ParsedWorkerLine::Progress { completed: 4, total: 10 });
}
```

Também cobrir JSON inválido como log, versão desconhecida como warning e fallback `PROGRESS 4/10`.

- [ ] **Step 4: Verificar RED**

Run: `cargo test --manifest-path desktop/src-tauri/Cargo.toml`

Expected: FAIL por módulos ou tipos ausentes.

- [ ] **Step 5: Implementar tipos, paths e parser mínimos**

Usar `serde`, `serde_json`, `thiserror` e APIs de path do Tauri. Nenhum `unwrap()` em dados vindos do frontend.

- [ ] **Step 6: Verificar GREEN e lint**

Run: `cargo test --manifest-path desktop/src-tauri/Cargo.toml`

Run: `cargo clippy --manifest-path desktop/src-tauri/Cargo.toml --all-targets -- -D warnings`

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add desktop/src-tauri
git commit -m "feat: definir contratos e validacao do backend Tauri"
```

---

### Task 5: Builders de argumentos e supervisor de jobs

**Files:**
- Create: `desktop/src-tauri/src/commands/args.rs`
- Create: `desktop/src-tauri/src/commands/mod.rs`
- Create: `desktop/src-tauri/src/jobs/mod.rs`
- Create: `desktop/src-tauri/src/jobs/runner.rs`
- Create: `desktop/src-tauri/src/jobs/supervisor.rs`
- Modify: `desktop/src-tauri/src/lib.rs`

**Interfaces:**
- Produces: builders para scan, completa, retry, no-tokens, low-cost, apply e restore.
- Produces: `JobSupervisor` que cria IDs internamente, rastreia children e cancela somente jobs próprios.
- Produces: comandos Tauri específicos; nenhum comando aceita `Vec<String>` do frontend.

- [ ] **Step 1: Escrever testes falhos de cada builder**

Comparar argumentos com os comandos já montados pelo Tkinter e com os parsers Python. Cobrir extensões repetidas, TM global/jogo e parâmetros condicionais dos modos.

- [ ] **Step 2: Escrever o teste negativo de apply**

Confirmar que `ApplyRequest` não possui campo para a flag e que apenas `ConfirmedApply` válido produz `--i-approve-write-game-files`.

- [ ] **Step 3: Verificar RED dos builders**

Run: `cargo test --manifest-path desktop/src-tauri/Cargo.toml`

Expected: FAIL por módulo ausente.

- [ ] **Step 4: Implementar builders mínimos**

Retornar programa lógico e `Vec<OsString>` criado apenas pelo backend. Não usar concatenação de shell.

- [ ] **Step 5: Escrever testes falhos do supervisor com runner falso**

Cobrir started → progress → finished, falha de spawn, cancelamento idempotente, ID desconhecido e saída parcial.

- [ ] **Step 6: Verificar RED do supervisor**

Run: `cargo test --manifest-path desktop/src-tauri/Cargo.toml`

Expected: FAIL porque o supervisor ainda não existe.

- [ ] **Step 7: Implementar supervisor e runner real**

Usar `tauri-plugin-shell` para os sidecars, processar stdout/stderr e emitir `JobEvent` pelo Channel. Armazenar handles por ID gerado no Rust.

- [ ] **Step 8: Implementar semântica de término**

Mapear `no-tokens` código 1 + relatório de pendências para `needsReview`; outros códigos não zero para `failed`; código zero sem artefato obrigatório não vira sucesso.

- [ ] **Step 9: Verificar GREEN, clippy e regressão Rust**

Run: `cargo test --manifest-path desktop/src-tauri/Cargo.toml`

Run: `cargo clippy --manifest-path desktop/src-tauri/Cargo.toml --all-targets -- -D warnings`

Expected: PASS.

- [ ] **Step 10: Commit**

```bash
git add desktop/src-tauri
git commit -m "feat: supervisionar workers Python pelo Tauri"
```

---

### Task 6: Relatórios, artefatos e confirmação segura

**Files:**
- Create: `desktop/src-tauri/src/reports.rs`
- Create: `desktop/src-tauri/src/confirmation.rs`
- Modify: `desktop/src-tauri/src/commands/mod.rs`
- Modify: `desktop/src-tauri/src/contracts.rs`
- Modify: `desktop/src-tauri/src/lib.rs`

**Interfaces:**
- Produces: `load_review(project_id, filter, page, page_size) -> ReviewPage`.
- Produces: `prepare_apply(request) -> ApplySummary` e confirmação vinculada ao hash do resumo.
- Produces: `prepare_restore(request) -> RestoreSummary`.
- Produces: `open_artifact(artifact_id)` limitado ao registro de artefatos.
- Produces: importação de TM por cópia e deduplicação existente.

- [ ] **Step 1: Escrever testes falhos de paginação e filtro**

Usar CSV fixture com BOM. Cobrir status, ordenação permitida, limite máximo de página e caminho ausente.

- [ ] **Step 2: Escrever testes falhos de confirmação**

Cobrir token vinculado a destino + manifesto + hash, expiração após mudança e impossibilidade de reaproveitar confirmação.

- [ ] **Step 3: Escrever testes falhos de escopo**

Confirmar que `open_artifact` rejeita caminho externo e que importação copia a TM sem remover a origem.

- [ ] **Step 4: Verificar RED**

Run: `cargo test --manifest-path desktop/src-tauri/Cargo.toml`

Expected: FAIL por módulos ausentes.

- [ ] **Step 5: Implementar leitura e confirmações mínimas**

Usar crate `csv` para leitura, `sha2` para o vínculo do resumo e IDs opacos criados no Rust. Não aceitar paths arbitrários no comando de abertura.

- [ ] **Step 6: Verificar GREEN e lint**

Run: `cargo test --manifest-path desktop/src-tauri/Cargo.toml`

Run: `cargo clippy --manifest-path desktop/src-tauri/Cargo.toml --all-targets -- -D warnings`

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add desktop/src-tauri
git commit -m "feat: proteger relatorios apply e restore"
```

---

### Task 7: Estado React e cliente IPC tipado

**Files:**
- Create: `desktop/src/domain/contracts.ts`
- Create: `desktop/src/state/workflow.tsx`
- Create: `desktop/src/state/workflow.test.tsx`
- Create: `desktop/src/ipc/client.ts`
- Create: `desktop/src/ipc/client.test.ts`

**Interfaces:**
- Produces: contratos TypeScript espelhando `serde` camelCase.
- Produces: reducer com estados `blocked`, `ready`, `running`, `completed`, `attention`, `error`.
- Produces: cliente IPC por operação e `cancelJob(jobId)`.

- [ ] **Step 1: Escrever testes falhos do reducer**

Cobrir progressão, retorno a etapa anterior sem perda dos campos, no-tokens com `needsReview`, erro recuperável e cancelamento.

- [ ] **Step 2: Verificar RED**

Run: `npm.cmd --prefix desktop test -- --run src/state/workflow.test.tsx`

Expected: FAIL por módulo ausente.

- [ ] **Step 3: Implementar reducer mínimo**

Manter estado funcional num único reducer; evitar store global adicional.

- [ ] **Step 4: Escrever testes falhos do IPC**

Mockar somente a borda `@tauri-apps/api/core`. Confirmar nomes de comando, payloads tipados, Channel por job e ausência de API genérica.

- [ ] **Step 5: Implementar cliente IPC mínimo**

Uma função por comando aprovado. Converter erros IPC para um `AppError` exibível e preservar detalhes técnicos no log.

- [ ] **Step 6: Verificar GREEN, types e lint**

Run: `npm.cmd --prefix desktop test -- --run`

Run: `npm.cmd --prefix desktop run build`

Run: `npm.cmd --prefix desktop run lint`

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add desktop/src/domain desktop/src/state desktop/src/ipc
git commit -m "feat: modelar fluxo e IPC da interface Tauri"
```

---

### Task 8: Sistema visual Fluent Night e shell acessível

**Files:**
- Create: `desktop/src/styles/tokens.css`
- Create: `desktop/src/styles/global.css`
- Create: `desktop/src/styles/components.css`
- Create: `desktop/src/styles/motion.css`
- Create: `desktop/src/components/AppShell.tsx`
- Create: `desktop/src/components/StageNavigation.tsx`
- Create: `desktop/src/components/StatusBanner.tsx`
- Create: `desktop/src/components/InfoTooltip.tsx`
- Create: `desktop/src/components/ConfirmDialog.tsx`
- Create: `desktop/src/components/JobProgress.tsx`
- Create: `desktop/src/components/ActivityBar.tsx`
- Create: `desktop/src/components/LogPanel.tsx`
- Create: `desktop/src/components/components.test.tsx`
- Modify: `desktop/src/App.tsx`

**Interfaces:**
- Produces: shell fixo de quatro etapas e componentes sem dependência de lógica Python.
- Produces: tooltip com hover, foco e Escape; diálogo com foco preso e restaurado.

- [ ] **Step 1: Escrever testes falhos de semântica e teclado**

Cobrir landmarks, ordem das etapas, `aria-current`, banner com texto além de cor, tooltip por foco/Escape e retorno do foco do diálogo.

- [ ] **Step 2: Verificar RED**

Run: `npm.cmd --prefix desktop test -- --run src/components/components.test.tsx`

Expected: FAIL por componentes ausentes.

- [ ] **Step 3: Implementar tokens e componentes mínimos**

Aplicar os hex aprovados, Segoe UI/Cascadia Code, grid de 4 px, foco `:focus-visible`, áreas úteis adequadas e `prefers-reduced-motion`.

Assinatura visual: a barra de etapas funciona como uma trilha de processamento técnico, com conectores discretos que mudam por estado textual e ícone; nenhuma decoração compete com os dados do jogo.

- [ ] **Step 4: Verificar GREEN e inspeção de contraste**

Run: `npm.cmd --prefix desktop test -- --run src/components/components.test.tsx`

Run: `npm.cmd --prefix desktop run build`

Expected: PASS. Registrar os contrastes dos tokens usados em texto, borda e foco.

- [ ] **Step 5: Commit**

```bash
git add desktop/src/styles desktop/src/components desktop/src/App.tsx
git commit -m "feat: implementar shell Fluent Night acessivel"
```

---

### Task 9: Etapas Preparar e Traduzir completas

**Files:**
- Create: `desktop/src/features/prepare/PrepareStage.tsx`
- Create: `desktop/src/features/prepare/PrepareStage.test.tsx`
- Create: `desktop/src/features/translate/TranslateStage.tsx`
- Create: `desktop/src/features/translate/TranslateStage.test.tsx`
- Modify: `desktop/src/App.tsx`

**Interfaces:**
- Consumes: workflow e cliente IPC da Task 7.
- Produces: scanner e os modos `full`, `noTokens`, `lowCost`.

- [ ] **Step 1: Escrever testes falhos de Preparar**

Cobrir validação de pasta/saída, opções avançadas, dedupe, proteção de plugin, iniciar, parar e consumo de progresso.

- [ ] **Step 2: Implementar Preparar mínimo e verificar GREEN**

Run: `npm.cmd --prefix desktop test -- --run src/features/prepare/PrepareStage.test.tsx`

Expected: PASS depois da implementação.

- [ ] **Step 3: Escrever testes falhos dos três modos**

Cobrir descrição persistente, tooltip, campos condicionais, default completa, no-tokens sem Ollama e low-cost com threshold.

- [ ] **Step 4: Verificar RED de Traduzir**

Run: `npm.cmd --prefix desktop test -- --run src/features/translate/TranslateStage.test.tsx`

Expected: FAIL por componente ausente.

- [ ] **Step 5: Implementar Traduzir mínimo**

Usar radiogroup semântico para os modos. Desabilitar duplo envio durante job e manter parâmetros ao trocar de etapa.

- [ ] **Step 6: Verificar GREEN, types e lint**

Run: `npm.cmd --prefix desktop test -- --run`

Run: `npm.cmd --prefix desktop run build`

Run: `npm.cmd --prefix desktop run lint`

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add desktop/src/features/prepare desktop/src/features/translate desktop/src/App.tsx
git commit -m "feat: migrar preparacao e modos de traducao"
```

---

### Task 10: Etapas Revisar e Aplicar completas

**Files:**
- Create: `desktop/src/features/review/ReviewStage.tsx`
- Create: `desktop/src/features/review/ReviewStage.test.tsx`
- Create: `desktop/src/features/apply/ApplyStage.tsx`
- Create: `desktop/src/features/apply/ApplyStage.test.tsx`
- Modify: `desktop/src/App.tsx`

**Interfaces:**
- Consumes: paginação Rust, registro de artefatos e confirmações.
- Produces: revisão filtrável, retry, apply e restore.

- [ ] **Step 1: Escrever testes falhos de Revisar**

Cobrir contadores, filtros, ordenação, paginação, `needsReview`, retry e abertura por ID de artefato.

- [ ] **Step 2: Implementar Revisar mínimo**

Usar TanStack Table como modelo headless. Tabela mantém headers semânticos e navegação previsível; virtualização não entra sem medição.

- [ ] **Step 3: Verificar GREEN de Revisar**

Run: `npm.cmd --prefix desktop test -- --run src/features/review/ReviewStage.test.tsx`

Expected: PASS.

- [ ] **Step 4: Escrever testes falhos de Aplicar**

Cobrir resumo obrigatório, duas confirmações, invalidação após mudança de destino, flag ausente do payload frontend, restore e separação das ações destrutivas.

- [ ] **Step 5: Implementar Aplicar mínimo**

O primeiro diálogo apresenta o resumo; o segundo exige confirmar o destino exibido. O token opaco retornado pelo Rust é consumido uma única vez.

- [ ] **Step 6: Verificar GREEN, types e lint**

Run: `npm.cmd --prefix desktop test -- --run`

Run: `npm.cmd --prefix desktop run build`

Run: `npm.cmd --prefix desktop run lint`

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add desktop/src/features/review desktop/src/features/apply desktop/src/App.tsx
git commit -m "feat: migrar revisao aplicacao e restore"
```

---

### Task 11: Integração, persistência e testes de contrato ponta a ponta

**Files:**
- Create: `desktop/src-tauri/tests/fixtures/fake_worker.py`
- Create: `desktop/src-tauri/tests/job_integration.rs`
- Create: `desktop/src/test/app.integration.test.tsx`
- Create: `translation_reference/tests/test_cli_event_integration.py`
- Modify: arquivos Rust/React somente quando um teste reproduzir a lacuna.

**Interfaces:**
- Produces: prova de paridade dos contratos e recuperação de execução parcial.

- [ ] **Step 1: Escrever integração falha do worker falso**

Simular progresso, artefato, stderr, cancelamento e saída malformada. O teste deve provar o mapeamento completo até `JobOutcome`.

- [ ] **Step 2: Verificar RED e implementar a menor correção**

Run: `cargo test --manifest-path desktop/src-tauri/Cargo.toml --test job_integration`

Expected: FAIL antes da ligação de integração; PASS depois da correção mínima.

- [ ] **Step 3: Escrever fluxo React falho de ponta a ponta**

Com IPC falso: preparar → scan concluído → traduzir no-tokens → needsReview → revisar → resumo de apply. Confirmar estados e valores preservados.

- [ ] **Step 4: Verificar RED e implementar a menor correção**

Run: `npm.cmd --prefix desktop test -- --run src/test/app.integration.test.tsx`

Expected: FAIL antes da integração; PASS depois.

- [ ] **Step 5: Testar os entrypoints Python com fixtures**

Run: `py -3.14 -m pytest translation_reference/tests/test_cli_event_integration.py -q`

Expected: scanner e modos sem escrita real emitem contratos válidos; no-tokens preserva código 1 para pendências.

- [ ] **Step 6: Executar todas as suítes**

Run: `py -3.14 -m pytest translation_reference/tests -q`

Run: `cargo test --manifest-path desktop/src-tauri/Cargo.toml`

Run: `npm.cmd --prefix desktop test -- --run`

Expected: todas com código 0.

- [ ] **Step 7: Commit**

```bash
git add desktop translation_reference/tests/test_cli_event_integration.py
git commit -m "test: validar fluxo Tauri com workers Python"
```

---

### Task 12: Build NSIS, documentação e roadmap

**Files:**
- Modify: `desktop/src-tauri/tauri.conf.json`
- Modify: `README.md`
- Modify: `translation_reference/build/README_BUILD.md`
- Modify: `ROADMAP.md`
- Test: todos os arquivos de teste anteriores.

**Interfaces:**
- Produces: instalador NSIS x64 e instruções reproduzíveis.
- Produces: roadmap com data, contagens e limitações medidas, sem antecipar sucesso.

- [ ] **Step 1: Construir sidecars finais**

Run: `py -3.14 translation_reference/build/build_tauri_sidecars.py --target all --target-triple x86_64-pc-windows-msvc`

Expected: dois `.exe` no diretório de binaries e `--help` com código 0.

- [ ] **Step 2: Executar gates de release antes do bundle**

Run: `py -3.14 -m pytest translation_reference/tests -q`

Run: `cargo test --manifest-path desktop/src-tauri/Cargo.toml`

Run: `cargo clippy --manifest-path desktop/src-tauri/Cargo.toml --all-targets -- -D warnings`

Run: `npm.cmd --prefix desktop test -- --run`

Run: `npm.cmd --prefix desktop run lint`

Run: `npm.cmd --prefix desktop run build`

Expected: todos com código 0.

- [ ] **Step 3: Gerar NSIS**

Run: `npm.cmd --prefix desktop run tauri build -- --bundles nsis`

Expected: instalador `*-setup.exe` produzido sob `desktop/src-tauri/target/release/bundle/nsis/`.

- [ ] **Step 4: Fazer smoke instalado no Windows 11**

Validar abertura sem Python, seleção de pasta Unicode, scanner em fixture, no-tokens, low-cost com motor indisponível, cancelamento, abertura de relatório e preservação dos dados após desinstalação. Apply em jogo real permanece proibido.

- [ ] **Step 5: Atualizar documentação com evidências**

No README, documentar desenvolvimento, fallback Tkinter, dados e build. No README de build, documentar Python, Node, Rust, sidecars e NSIS. No ROADMAP, registrar apenas contagens e builds obtidos nos passos anteriores, marcar a migração Tauri e listar limitações que continuarem reais.

- [ ] **Step 6: Verificar documentação e working tree**

Run: `rg -n "447 testes|Fase 5.*pendente|Tkinter com scroll" README.md ROADMAP.md`

Expected: nenhuma métrica obsoleta apresentada como atual.

Run: `git diff --check`

Expected: código 0.

- [ ] **Step 7: Commit**

```bash
git add desktop/src-tauri/tauri.conf.json README.md translation_reference/build/README_BUILD.md ROADMAP.md
git commit -m "docs: concluir roadmap da migracao Tauri"
```

---

## Final Review Gate

- [ ] Gerar diff completo desde o commit anterior ao plano.
- [ ] Despachar revisor independente com a especificação, este plano, SHAs base/head e comandos já executados.
- [ ] Corrigir todo achado Critical ou Important com novo teste RED antes da correção.
- [ ] Solicitar re-review focado dos achados corrigidos.
- [ ] Reexecutar Python, Rust, Clippy, React, lint, frontend build, sidecars e NSIS.
- [ ] Confirmar que `run_scanner_app.bat` ainda existe; sua remoção não pertence a este plano sem nova aprovação final.
- [ ] Registrar limitações restantes no ROADMAP, sem ocultar falhas de ambiente ou smoke manual pendente.

## Completion Evidence

O trabalho só pode ser declarado concluído com saída recente dos comandos:

```powershell
py -3.14 -m pytest translation_reference/tests -q
cargo test --manifest-path desktop/src-tauri/Cargo.toml
cargo clippy --manifest-path desktop/src-tauri/Cargo.toml --all-targets -- -D warnings
npm.cmd --prefix desktop test -- --run
npm.cmd --prefix desktop run lint
npm.cmd --prefix desktop run build
npm.cmd --prefix desktop run tauri build -- --bundles nsis
```

Além dos comandos, o revisor deve confirmar cobertura da especificação e ausência de shell arbitrário no frontend.
