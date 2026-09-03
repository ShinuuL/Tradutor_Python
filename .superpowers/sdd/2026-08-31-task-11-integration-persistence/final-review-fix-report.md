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
