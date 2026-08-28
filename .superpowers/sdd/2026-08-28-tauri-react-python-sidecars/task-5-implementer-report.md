# Task 5 — relatório de implementação

## Escopo entregue

- Builders de argumentos por operação usando `SidecarProgram` lógico e `Vec<OsString>` criado somente no Rust.
- Builders para scan, tradução completa, retry, no-tokens, low-cost, apply e restore; todos acrescentam `--events-jsonl` sem montar shell.
- `ApplyRequest` não contém flag de escrita. Somente `ConfirmedApply`, com campos privados e sem desserialização IPC, inclui `--i-approve-write-game-files`.
- `JobSupervisor` cria IDs `job-N` internamente, mantém somente handles dos próprios jobs, aplica exclusividade e torna o cancelamento idempotente.
- `ShellRunner` usa `tauri-plugin-shell` com `sidecar(...).args(...).spawn()`, consome stdout/stderr e encaminha linhas ao parser já existente.
- Término: `no-tokens` código 1 com `pendingReport` produz `needs_review`; outros códigos não-zero falham; código zero sem todos os artefatos obrigatórios falha.
- O comando `start_translation` chama `TranslationRequest::validate_in_project` antes de pedir ao supervisor que crie o sidecar.

## TDD registrado

### RED — builders

`cargo test --manifest-path desktop/src-tauri/Cargo.toml` falhou como esperado: `ScanBuildOptions`, requests tipados e builders ainda não existiam.

### GREEN — builders

Após a implementação, os testes de scan com extensões repetidas, TM global/por jogo, modos condicionais, restore e apply selado passaram.

### RED — supervisor

`cargo test --manifest-path desktop/src-tauri/Cargo.toml` falhou como esperado: os contratos `JobRunner`, `JobSupervisor`, `JobId` e cancelamento ainda não existiam.

### GREEN — supervisor e comando de tradução

Os testes cobrem ciclo started/progress/finished, falha de spawn, exclusividade, cancelamento idempotente, ID desconhecido, stderr/saída parcial, `no-tokens` e artefato obrigatório. Há também teste que comprova que uma solicitação de tradução fora do projeto é rejeitada antes de qualquer spawn.

## Verificação recente

- `cargo test --manifest-path desktop/src-tauri/Cargo.toml` — 27 aprovados.
- `cargo clippy --manifest-path desktop/src-tauri/Cargo.toml --all-targets -- -D warnings` — aprovado.
- Não foram executados jogos reais, sidecars reais, Tkinter ou arquivos `.bat`.
