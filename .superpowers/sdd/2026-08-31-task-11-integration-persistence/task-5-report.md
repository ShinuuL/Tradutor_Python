# Task 5 report — Fluxo React ponta a ponta e verificação final

Date: 2026-09-02

## Status

Fix round 1/5 concluído. O fluxo React agora substitui qualquer `state.review` antigo quando um novo job `noTokens` começa, e o par gerenciado de revisão passa a nascer do `projectId` devolvido pelo backend no próprio `start_no_tokens`, sem depender de hidratação prévia ou de reconciliação por path livre.

## Alterações

- `desktop/src/App.e2e.test.tsx`
  - O teste original passou a cobrir explicitamente a primeira sessão com `recentProjects: []`.
  - Novo E2E real com duas revisões consecutivas: primeiro relatório `game-1`, depois novo `noTokens -> needs_review` para `game-2`, validando que retry/apply usam apenas o par gerenciado mais recente.
- `desktop/src/state/workflow.tsx`
  - `jobStarted` para `scan` e `noTokens` limpa qualquer `review` anterior.
  - `jobFinished(needs_review)` para `noTokens` passa a instalar somente `{ projectId }` do job ativo, deixando o `reportArtifactId` chegar depois por `loadReview`.
- `desktop/src/state/workflow.test.tsx`
  - Regressões cobrindo limpeza do par antigo e adoção do `projectId` do job atual.
- `desktop/src/domain/contracts.ts`
  - Novo DTO `ManagedJobStart`.
- `desktop/src/ipc/client.ts`
  - `startNoTokens` agora retorna `ManagedJobStart`.
- `desktop/src/features/translate/TranslateStage.tsx`
  - O dispatch de `jobStarted` usa o `projectId` gerenciado quando o modo é `noTokens`.
- `desktop/src/ipc/client.test.ts`
  - Cobertura do retorno tipado de `startNoTokens`.
- `desktop/src-tauri/src/contracts.rs`
  - Novo contrato Rust `ManagedJobStart` com serialização camelCase.
- `desktop/src-tauri/src/commands/mod.rs`
  - `start_no_tokens` agora responde `{ jobId, projectId }`, ambos gerenciados pelo backend.

## Evidência RED → GREEN

RED inicial no frontend:

```text
npm.cmd test -- --run src/App.e2e.test.tsx src/features/translate/TranslateStage.test.tsx src/state/workflow.test.tsx

FAIL src/App.e2e.test.tsx
- first-session managed no-tokens review path: table "Itens para revisão" não aparecia
- second no-tokens review path: segundo ciclo ainda podia prender o fluxo ao estado anterior
```

Diagnóstico confirmado:

- O reducer já aceitava `projectId`, mas `TranslateStage` ainda tratava `startNoTokens` como `string`.
- Sem o `projectId` gerenciado do job atual, a revisão dependia de hidratação/path antigo e o segundo ciclo podia reaproveitar associação velha.

GREEN focalizado:

```text
npm.cmd test -- --run src/App.e2e.test.tsx src/ipc/client.test.ts src/features/translate/TranslateStage.test.tsx src/state/workflow.test.tsx

4 files passed, 38 tests passed
```

## Verificação final

- `npm.cmd test -- --run`
  - PASS: 11 arquivos, 78 testes
- `npm.cmd run lint`
  - PASS
- `npm.cmd run build`
  - PASS
- `cargo test --manifest-path desktop/src-tauri/Cargo.toml`
  - PASS: 96 unitários Rust + 4 worker contract tests
- `cargo clippy --manifest-path desktop/src-tauri/Cargo.toml -- -D warnings`
  - PASS
- `git diff --check`
  - PASS

Python:

- `C:\Users\kinga\AppData\Local\Python\bin\python.exe -m pytest translation_reference\tests`
  - No sandbox: 516 passed, 58 skipped, 4 falhas ambientais (`WinError 6` em `subprocess` e Tcl ausente)
  - Fora do sandbox: 570 passed, 5 errors, 3 failed
- `C:\Users\kinga\AppData\Local\Python\bin\python.exe -m pytest translation_reference\tests\test_build_tauri_sidecars.py --basetemp .pytest-tmp`
  - 12 passed, 1 failed
  - O `--basetemp` elimina os 5 errors de `tmp_path`/`PermissionError` em `%LOCALAPPDATA%\Temp\pytest-of-kinga`
- `C:\Users\kinga\AppData\Local\Programs\Python\Python312\python.exe -m unittest translation_reference.tests.test_build_cli`
  - PASS: 2 testes

## Segurança e escopo

- Retry e Apply continuam fechados em `projectId` + `reportArtifactId` gerenciados; nenhum path livre foi reintroduzido.
- Nenhum token, autorização, flag destrutiva ou segredo foi persistido ou enviado pelos DTOs novos.
- O `reportArtifactId` antigo deixa de sobreviver a um novo ciclo `noTokens`.

## Preocupações

- Permanece 1 falha de ambiente reproduzível em `translation_reference/tests/test_build_tauri_sidecars.py::test_built_sidecars_show_help_on_windows_x64`: `subprocess.run(..., capture_output=True)` quebra com `WinError 6`/`WinError 50` sob o runtime `C:\Users\kinga\AppData\Local\Python\pythoncore-3.14-64\python.exe` usado por `sys.executable` dentro do harness. Isso não apontou para regressão nos arquivos alterados e não se reproduziu nos 2 testes de CLI quando executados com `Python312`.
- `cargo test` ainda emite o warning preexistente `linker_messages`; `clippy -D warnings` permanece limpo.
