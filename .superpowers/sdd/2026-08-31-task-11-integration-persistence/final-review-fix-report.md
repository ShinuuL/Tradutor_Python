# Final review fix report — Task 11 persistence and IPC hardening

Date: 2026-09-03

## Status

Concluído. A onda final de correção da Task 11 agora persiste jobs em andamento com estado seguro nos marcos `started` e `artifact`, converte qualquer execução interrompida em `cancelled` no startup sem retomar `apply`, reidrata artefatos persistidos para IDs de runtime utilizáveis em `preview/open/history`, e remove caminhos livres de TM do estado/UI/payloads do frontend.

## Alterações

- `desktop/src-tauri/src/persistence.rs`
  - O `PersistingJobEventSink` passou a persistir um `PersistedJob` aberto em `started` e a atualizar os `artifact_ids` em cada evento de artefato.
  - Novos testes de crash/restart cobrem recuperação segura sem auto-retomada.
- `desktop/src-tauri/src/reports.rs`
  - Novo `ReportState::from_persisted_artifacts(...)` revalida hash, escopo de projeto e ID persistido antes de recolocar o artefato no registro em memória.
  - Artefatos persistidos de manifesto voltam com `latest_manifest_artifact_id` utilizável.
- `desktop/src-tauri/src/lib.rs`
  - O startup agora sobe `ReportState` a partir do snapshot persistido já saneado.
- `desktop/src-tauri/src/commands/args.rs`
  - `NoTokensRequest` e `LowCostRequest` deixaram de aceitar `game_tm` e `global_tm` do frontend.
  - Os testes de contratos agora rejeitam esses campos extras por desserialização.
- `desktop/src/domain/contracts.ts`
  - Os DTOs `NoTokensRequest` e `LowCostRequest` não expõem mais `gameTm`/`globalTm`.
- `desktop/src/ipc/client.ts`
  - As chamadas `startNoTokens` e `startLowCost` montam payloads whitelisted, descartando qualquer campo extra.
- `desktop/src/state/workflow.tsx`
  - O estado de tradução não carrega mais paths livres de memória.
- `desktop/src/features/translate/TranslateStage.tsx`
  - A UI removeu os controles de memória livres e envia apenas argumentos gerenciados.
- Testes React/Rust
  - Cobertura nova para ausência de caminhos livres, reidratação por ID persistido, rejeição de hash obsoleto e recuperação de jobs interrompidos.

## Verificação

- `cargo test --manifest-path desktop/src-tauri/Cargo.toml`
  - PASS: 100 testes unitários/integrados Rust + 4 worker contract tests
- `cargo clippy --manifest-path desktop/src-tauri/Cargo.toml -- -D warnings`
  - PASS
- `C:/Users/kinga/AppData/Local/Python/bin/python.exe -m pytest translation_reference/tests -q`
  - PASS: 519 passed, 59 skipped, 12 subtests passed
- `npm.cmd test -- --run`
  - PASS: 11 arquivos, 80 testes
- `npm.cmd run lint`
  - PASS
- `npm.cmd run build`
  - PASS
- `git diff --check -- <arquivos da Task11>`
  - PASS sem whitespace errors; apenas warnings esperados de CRLF do Git no Windows

## Segurança

- Nenhum token, autorização, segredo, flag destrutiva ou path não validado foi persistido.
- O frontend não controla mais a localização de TM; `AppPaths` continua como autoridade única.
- O startup não auto-retoma `apply` e preserva apenas links para artefatos ainda revalidados.

## Preocupação

- O `pytest` terminou verde, mas ainda emite um `PytestCacheWarning` ao tentar gravar em `.pytest_cache` neste ambiente Windows. Não é regressão funcional da Task 11, porém vale limpar/ajustar a pasta de cache se quisermos uma saída totalmente silenciosa.

## Update 2

Date: 2026-09-03

- Re-review corrigido: a identidade persistida do artefato agora é rederivada de `project_id + kind + relative managed path + sha256`, e tanto `persistence` quanto `ReportState` recusam registros cujo `artifact_id` não bata exatamente com essa derivação.
- `kind` deixou de ser aceito como string “só não vazia”: agora precisa pertencer ao esquema permitido e também combinar com o nome/extensão esperados do arquivo revalidado (`scanJsonl`, `translationCsv`, `translationReport`, `noTokensCsv`, `pendingReport`, `lowCostCsv`, `lowCostReport`, `appliedManifest`, `restoreManifest`).
- Com isso, adulterações de `artifact_id` ou `kind` no snapshot são omitidas no load e não conseguem virar entradas do registro de runtime após restart.

Testes novos desta rodada:

- `reports::tests::persisted_artifact_rehydration_rejects_a_tampered_id`
- `reports::tests::persisted_artifact_rehydration_rejects_a_tampered_kind`
- `persistence::tests::omits_artifacts_and_job_links_when_disk_tampering_changes_the_artifact_id`
- `persistence::tests::omits_artifacts_and_job_links_when_disk_tampering_changes_the_kind`

Verificação desta rodada:

- `cargo test persisted_artifact_rehydration_rejects_a_tampered_id --manifest-path desktop/src-tauri/Cargo.toml`
  - PASS
- `cargo test persisted_artifact_rehydration_rejects_a_tampered_kind --manifest-path desktop/src-tauri/Cargo.toml`
  - PASS
- `cargo test omits_artifacts_and_job_links_when_disk_tampering_changes_the_artifact --manifest-path desktop/src-tauri/Cargo.toml`
  - PASS
- `cargo test --manifest-path desktop/src-tauri/Cargo.toml`
  - PASS: 104 unit/integration tests + 4 worker contract tests
- `cargo clippy --manifest-path desktop/src-tauri/Cargo.toml -- -D warnings`
  - PASS

Preocupação desta rodada:

- `cargo test` continua emitindo apenas o warning preexistente `linker_messages` do toolchain Windows; o código e os testes novos ficaram verdes.
