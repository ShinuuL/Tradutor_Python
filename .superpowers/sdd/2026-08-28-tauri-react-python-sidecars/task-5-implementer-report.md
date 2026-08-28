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

## Fix round 1

### Correções

- `ShellRunner` agora passa somente o nome lógico do sidecar ao plugin (`extract_non_english_text` ou `translate_game_text`); os testes preservam o caminho esperado dos binários de desenvolvimento Windows com target triple.
- Cada variante de `JobEvent` serializa `jobId`. O supervisor cria o ID internamente e inclui o mesmo valor em `started`, eventos intermediários e `finished`, preservando a ordem do stream.
- `ArtifactValidator` canonicaliza uma raiz de projeto controlada e aceita apenas arquivos existentes dentro dela. Artefatos ausentes ou externos são registrados como aviso e não satisfazem a conclusão.
- Tradução normal/retry exigem CSV e relatório; low-cost exige CSV e relatório low-cost. No-tokens preserva CSV + relatório de pendências para `needs_review` no código 1.
- Retry, no-tokens e low-cost agora reutilizam a validação de scan/output dentro do projeto antes do runner, validam `chunkSize` e recusam `threshold` zero/`engineName` vazio.
- Falhas de `kill` retornam `CancelResult::Failed` com a causa, sem marcar o job como cancelado.

### RED/GREEN

Os testes RED falharam por ausência de nome lógico/resolução, `jobId` nos DTOs, validador de artefato, comandos de validação por projeto e resultado de cancelamento com erro. Após as correções, `cargo test --manifest-path desktop/src-tauri/Cargo.toml` passou com 31 testes e `cargo clippy --manifest-path desktop/src-tauri/Cargo.toml --all-targets -- -D warnings` passou.
