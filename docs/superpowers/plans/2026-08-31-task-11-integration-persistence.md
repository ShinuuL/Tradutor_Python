# Task 11 — Integracao, persistencia e contratos ponta a ponta Implementation Plan

**Goal:** Persistir somente estado seguro e recuperável, revalidar referências no Rust e comprovar o fluxo React → Tauri → worker em fixtures.

**Architecture:** Um módulo Rust de persistência, fundado em `AppPaths`, grava preferências seguras e o índice/histórico de projetos sob `%LOCALAPPDATA%/TradutorDGames`; projetos e artefatos continuam sob Documents. Na reabertura, o backend revalida referências e descarta tokens, autorizações e paths adulterados. Os testes exercitam o mesmo supervisor/event parser com worker determinístico e IPC falso.

**Tech stack:** Rust/Tauri 2, React 19/Vitest, Python stdlib/pytest, SQLite existente para TM.

**Spec:** `docs/superpowers/specs/2026-08-31-task-11-integration-persistence-design.md`

## Global constraints

- Persistir apenas preferências seguras, IDs/referências gerenciadas e estados terminais de jobs.
- Nunca persistir `confirmationToken`, `authorizationToken`, flags destrutivas, segredos ou caminhos não revalidados.
- Nunca retomar apply automaticamente, apagar saída parcial, ou escrever fora de fixtures/paths gerenciados nos testes.
- Não implementar NSIS; pertence à Task 12.
- O teste ponta a ponta de UI depende das etapas Revisar/Aplicar completas da Task 10; manter essa dependência explícita.

### Task 1: Store Rust seguro e recuperação de estado

**Files:**
- Create: `desktop/src-tauri/src/persistence.rs`
- Modify: `desktop/src-tauri/src/lib.rs`, `desktop/src-tauri/src/paths.rs`, `desktop/src-tauri/src/contracts.rs`
- Test: testes unitários em `persistence.rs`

- [ ] Escrever testes que falhem para round-trip de preferências seguras, exclusão de tokens/flags, rejeição de path/artefato adulterado e conversão de job em aberto para `cancelled` após reinício.
- [ ] Implementar snapshots serializáveis com versão, escrita atômica e validação por `AppPaths`; expor comandos tipados de carregar/salvar preferências, projetos recentes e histórico paginado.
- [ ] Registrar estado terminal de jobs e marcar jobs não terminais como interrompidos no carregamento, preservando somente artefatos ainda válidos.
- [ ] Executar `cargo test persistence` e `cargo test` antes do commit.

### Task 2: Integrar persistência aos fluxos Rust e TM administrada

**Files:**
- Modify: `desktop/src-tauri/src/commands/mod.rs`, `desktop/src-tauri/src/jobs/supervisor.rs`, `desktop/src-tauri/src/reports.rs`
- Modify: `translation_reference/scripts/translate_game_text.py`, `translation_reference/scripts/lib/tm_db.py`
- Test: testes Rust de integração e testes Python de TM/eventos

- [ ] Escrever testes que falhem para registro de projeto/artefatos após eventos válidos, artefato adulterado omitido na reabertura, e caminho SQLite/TM recebido exclusivamente de `AppPaths`.
- [ ] Persistir projetos, relatório/scan/output registrados e histórico terminal via fronteira Rust; passar diretórios de TM administrados ao sidecar sem depender de cwd relativo.
- [ ] Executar testes Rust focalizados, `test_tm_db.py`, `test_cli_events.py` e testes de eventos JSONL antes do commit.

### Task 3: Hidratar o frontend e histórico paginado

**Files:**
- Modify: `desktop/src/domain/contracts.ts`, `desktop/src/ipc/client.ts`, `desktop/src/state/workflow.tsx`
- Modify: `desktop/src/ipc/client.test.ts`, `desktop/src/state/workflow.test.tsx`

- [ ] Escrever testes que falhem para hidratação de preferências/projeto recente, omissão de tokens e histórico paginado.
- [ ] Implementar DTOs e reducer para snapshot seguro, carregamento inicial e atualização apenas de valores permitidos.
- [ ] Executar testes IPC/workflow e build TypeScript antes do commit.

### Task 4: Worker falso e testes de integração Rust/Python

**Files:**
- Create: fixtures/worker falso dentro de `desktop/src-tauri/tests` ou módulo de teste existente
- Modify: testes de `events.rs`, `jobs/supervisor.rs` e Python relevantes

- [ ] Escrever testes que falhem para progresso, log, stderr, artefato válido/inválido, linha JSON malformada, cancelamento e cada `JobOutcome`.
- [ ] Implementar worker determinístico de teste e verificar parser, supervisor, escopo de artefato e preservação de stdout/códigos legados Python.
- [ ] Executar testes Rust e Python focalizados antes do commit.

### Task 5: Fluxo React ponta a ponta e verificação final

**Dependency:** Só executar após completar as etapas Revisar/Aplicar e diálogos da Task 10.

**Files:**
- Create/Modify: testes React do fluxo completo e componentes de Task 10 quando concluídos

- [ ] Escrever teste com IPC falso: Preparar → scan → sem tokens → needs_review → Revisar → resumo Apply, incluindo reload de preferências/histórico, filtros/retry e ausência de parâmetros livres.
- [ ] Implementar somente os pontos de integração necessários, preservando a separação Apply/Restore e foco acessível.
- [ ] Executar suíte completa: pytest relevante, `cargo test`, `cargo clippy -- -D warnings`, `npm test -- --run`, `npm run lint` e `npm run build`.
