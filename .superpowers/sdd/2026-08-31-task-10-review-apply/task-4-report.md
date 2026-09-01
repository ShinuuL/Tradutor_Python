# Task 4 Report — Aplicar e Restaurar com confirmação dupla

Date: 2026-09-01

Scope: implementação exclusiva da Task 4 da Task 10. Nenhuma persistência da Task 11, E2E, NSIS, contrato Rust ou escrita em arquivos de jogo foi adicionada.

## Outcome

- `ApplyStage` entrega fluxos separados de Aplicar e Restaurar.
- Cada fluxo apresenta um primeiro diálogo com o resumo selado e um segundo diálogo com confirmação explícita do destino.
- A confirmação envia somente `{ confirmationToken, summaryHash }` ao comando de autorização.
- O spawn subsequente recebe somente o `authorizationToken` opaco e o callback de eventos.
- Restore resolve `latestManifestArtifact()` e passa somente o ID registrado para `prepareRestore`.
- O job de apply/restore, seu estado e artefatos auditáveis permanecem visíveis na etapa.
- Falha de autorização ou spawn mantém o segundo diálogo, o destino e o checkbox selecionados, sem revelar detalhes internos.

## Design and implementation decisions

### Controlled dialog

`ConfirmDialog` agora recebe `open` e `onOpenChange` obrigatórios. Busy, erro, submissão e desabilitação de confirmação também são controlados por props.

- Radix Dialog continua responsável pelo trap modal.
- `onCloseAutoFocus` devolve foco ao trigger ou ao ref explícito da ação que abriu o diálogo.
- Escape fecha antes da submissão.
- Escape é impedido durante busy e após uma tentativa que consumiu o token.
- Voltar fica desabilitado durante busy, mas continua sendo uma saída explícita depois de erro.
- O erro fica dentro do diálogo com `role="alert"`.

### Apply

- A origem vem exclusivamente de `state.translate.outputDir`.
- O destino só pode ser escolhido em um `<select>` formado por `state.prepare.roots`; a etapa não possui campo livre para path.
- Trocar o destino descarta o resumo e a confirmação local anteriores.
- `prepareApply` produz o resumo e o token de confirmação.
- `confirmApply` recebe somente token + hash.
- `applyTranslation` recebe somente o token opaco de autorização.
- Uma trava síncrona por ref e o estado `submitted` impedem reenvio do mesmo token, inclusive sob ativação repetida no mesmo tick.

### Restore

- Não existe entrada de path ou manifesto no frontend.
- A etapa chama `latestManifestArtifact()` e usa o ID retornado em `prepareRestore`.
- Na ausência de manifesto autorizado, nenhum diálogo é aberto e `prepareRestore` não é chamado.
- `confirmRestore` recebe somente token + hash.
- `restoreBackup` recebe somente o token opaco de autorização.

### Workflow and App integration

- `App.tsx` renderiza `ApplyStage` no quarto estágio.
- `canSelectStage(..., "apply")` habilita a etapa apenas quando há raiz preparada, saída traduzida e job de tradução/retry/low-cost bem-sucedido.
- Depois que apply/restore começa, a etapa permanece selecionável para preservar o job e permitir recuperação/restauração após o término.
- Essa pequena alteração em `workflow.tsx` e seu teste foi necessária para que a integração solicitada em `App.tsx` não fosse código inalcançável e para que o job não desaparecesse da navegação.

### Visual and accessibility treatment

- Aplicar e Restaurar usam cards separados e rótulos textuais; cor não é o único sinal.
- Restore usa aviso textual de recuperação.
- Os arquivos afetados ficam em lista rolável e navegável.
- Inputs usam elementos nativos (`select` e `checkbox`) com foco global já existente.
- O CSS reutiliza exclusivamente os tokens Fluent Night e a escala de 4 px já presentes.

## TDD log

### Initial RED

Command attempted:

```powershell
npm test -- ApplyStage.test.tsx ConfirmDialog.test.tsx
```

Environment result:

- o wrapper `npm.ps1` foi bloqueado pela Execution Policy antes de iniciar o Vitest;
- a execução equivalente passou a usar `npm.cmd`.

Command:

```powershell
npm.cmd test -- ApplyStage.test.tsx ConfirmDialog.test.tsx
```

Expected failures observed:

- `ApplyStage.tsx` inexistente;
- `ConfirmDialog` fechava com Escape durante busy;
- a API anterior não expunha busy/error/submitted controlados.

### Focused GREEN

Command:

```powershell
npm.cmd test -- ApplyStage.test.tsx ConfirmDialog.test.tsx
```

Result:

- PASS
- 2 test files
- 11 tests

Covered behavior:

- resumo no primeiro diálogo de Apply e Restore;
- segundo diálogo e confirmação explícita do destino;
- cancelamento sem consumir token e retorno de foco;
- Escape antes do envio;
- trap e devolução de foco;
- busy e erro controlados;
- falha preservando diálogo, destino e checkbox;
- token opaco enviado no máximo uma vez;
- invalidação local do resumo quando o destino muda;
- ausência de manifesto autorizado;
- sucesso de Apply e Restore;
- job, outcome e artefatos auditáveis preservados na tela;
- ausência de manifesto/path/flag destrutiva no payload do spawn.

### Workflow regression RED/GREEN

Command:

```powershell
npm.cmd test -- workflow.test.tsx
```

RED result:

- 1 failure: a etapa Aplicar voltava a ser bloqueada quando o job `apply` substituía o job de tradução.

GREEN result after narrowing `canSelectStage`:

- PASS
- 21 tests

## Fresh verification

### Full React suite

```powershell
npm.cmd test -- --run
```

- PASS
- 10 test files
- 68 tests

### Lint

```powershell
npm.cmd run lint
```

- PASS
- 0 errors, 0 warnings

### TypeScript and production build

```powershell
npm.cmd run build
```

- PASS
- `tsc -b` succeeded
- Vite transformed 111 modules and produced the production bundle

### Formatting and static safety audit

- `npm.cmd ls prettier --depth=0`: Prettier is not installed in this workspace.
- No LSP tool is available in the active toolset; `tsc -b` and ESLint were used.
- `git diff --check`: no whitespace errors; only the repository's existing LF→CRLF warnings on Windows.
- Search of non-test TypeScript found no `--i-approve-write-game-files` or destructive approval flag.
- Inspection of the two spawn call sites confirms:
  - `applyTranslation(authorization.authorizationToken, onJobEvent)`
  - `restoreBackup(authorization.authorizationToken, onJobEvent)`

## Files changed

- `desktop/src/features/apply/ApplyStage.tsx` (new)
- `desktop/src/features/apply/ApplyStage.test.tsx` (new)
- `desktop/src/components/ConfirmDialog.tsx`
- `desktop/src/components/ConfirmDialog.test.tsx` (new; the briefing named this path, but it did not exist)
- `desktop/src/components/feedback.test.tsx` (adapted existing caller to the now-controlled contract)
- `desktop/src/App.tsx`
- `desktop/src/state/workflow.tsx` (minimal reachability/job-preservation integration)
- `desktop/src/state/workflow.test.tsx`
- `desktop/src/styles/fluent-night.css`
- `.superpowers/sdd/2026-08-31-task-10-review-apply/task-4-report.md`

## Scope and safety audit

- No arbitrary shell or command construction was added.
- No Python approval flag is present in frontend production code.
- No game file was read, written or modified by tests.
- No Rust, persistence, Task 11, E2E or installer code was changed.
- Existing unrelated untracked files (`desktop/src-tauri/tauri.dev-1421.json`, Task 11 plan and `graphify-out/`) were left untouched and are excluded from the commit.

## Concerns

- The existing typed IPC contract for `prepareApply` still represents the managed translated directory and registered game root as path strings. This task did not widen or redesign that established Rust/IPC boundary; the new UI prevents arbitrary entry by sourcing both values only from workflow-managed state. The actual spawn boundary remains token-only as required.
- Prettier and an LSP endpoint were not available; verification relied on the repository's configured ESLint, TypeScript compiler and Vite build.

## Review fix round 1/5

Date: 2026-09-01

Scope extension authorized by review: extend only the safe outbound Restore summary/backend validation required to identify the actual restore root. The original note above that no Rust was changed describes the initial implementation; this review round necessarily changes `reports.rs` without changing the token-only spawn boundary or accepting a frontend path.

### Findings addressed

1. **Authoritative restore target**
   - Added `gameRoot` to the outbound `RestoreSummary` TypeScript/Rust contract.
   - `prepare_restore` reads `game_root` from the already registered manifest, canonicalizes it and rejects missing/non-directory roots.
   - Every entry is checked before confirmation:
     - `file` must be a relative path composed only of normal components;
     - `bak` must be an existing `.bak` file;
     - the canonical backup must be inside the canonical game root;
     - it must equal exactly `gameRoot + file + .bak`;
     - `sha256_before` must be present and non-empty.
   - The validated `gameRoot` is included in `summaryHash`.
   - Both restore dialogs display the actual game root; the second checkbox has the exact accessible name `Confirmo que a restauração gravará em {gameRoot}` and no longer confirms `manifestPath` as the destination.
   - The frontend still sends only `manifestArtifactId` to preparation, `{ confirmationToken, summaryHash }` to confirmation and the opaque authorization token to spawn.

2. **Outside interaction after failed confirmation**
   - `ConfirmDialog` now applies the same `busy || submitted` guard to Escape and outside interaction.
   - A submitted error therefore remains visible under outside pointer/click interaction.
   - The explicit `Voltar` button remains enabled after the error, while retry with the consumed token remains disabled.

3. **Missing versus invalid/tampered manifest**
   - `latestManifestArtifact()` failure maps only to `Nenhum manifesto autorizado está disponível para restauração.`
   - A failure from `prepareRestore()` after an ID was resolved maps separately to `O manifesto autorizado não pôde ser validado. Não restaure; execute uma nova aplicação para gerar outro manifesto.`
   - Neither message exposes an internal command or backend error.

### Round 1 TDD log

Frontend RED command:

```powershell
npm.cmd test -- ApplyStage.test.tsx ConfirmDialog.test.tsx
```

Observed failures before production changes:

- submitted error dialog closed after outside interaction;
- Restore review did not display `gameRoot` and the checkbox still identified `manifestPath`;
- rejected `prepareRestore` still displayed the missing-manifest message.

Rust RED command:

```powershell
cargo test restore_
```

Observed failure before production changes:

- compile error `no field game_root on type RestoreSummary` from the new contract test.

An existing simplified restore fixture then correctly failed under the new validation and was upgraded to a valid current manifest containing `game_root`, matching `.bak` and `sha256_before`.

### Round 1 verification

Focused React:

```powershell
npm.cmd test -- ApplyStage.test.tsx ConfirmDialog.test.tsx
```

- PASS: 2 files, 13 tests.

Full React:

```powershell
npm.cmd test -- --run
```

- PASS: 10 files, 70 tests.

Frontend lint/build:

```powershell
npm.cmd run lint
npm.cmd run build
```

- PASS: ESLint without warnings/errors.
- PASS: `tsc -b` and Vite production build; 111 modules transformed.

Rust formatting/lint:

```powershell
cargo fmt --check
cargo clippy --all-targets -- -D warnings
```

- PASS.

Rust full suite:

```powershell
cargo test
```

- PASS on the fresh final run: 83 library tests + 4 worker integration tests + doc-tests.
- The first full run had one unrelated concurrent TM import assertion (`2` versus `1`); it passed immediately in isolation, and the complete rerun passed. No TM code was modified.

Static safety audit:

- `git diff --check`: no whitespace errors; only Windows LF→CRLF notices.
- No frontend field accepts a restore path.
- `restoreBackup(authorization.authorizationToken, onJobEvent)` remains unchanged and token-only.
- No Python write-approval flag was added to frontend or restore contract code.
