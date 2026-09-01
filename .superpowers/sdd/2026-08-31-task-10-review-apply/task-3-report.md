# Task 3 Report

Date: 2026-09-01

Scope: aplicar exclusivamente a correção da etapa `ReviewStage` da Task 10, mantendo apenas IDs registrados e sem implementar Apply/Restore.

## Root Cause

1. O teste de reconciliação pós-sucesso estava falhando por asserções ambíguas/incompatíveis com o DOM real:
   - `findByText("Motor local")` buscava no documento inteiro e encontrava múltiplas ocorrências válidas.
   - `toHaveTextContent("Motor local9Falhas1")` assumia contiguidade textual que não existe na lista completa de contadores.
2. O `ReviewStage` ainda tinha um erro real de compilação TypeScript:
   - `useRef<RetryRun>()` sem valor inicial, seguido de atribuições `undefined`, quebrava `npm run build`.

## TDD / Verification Log

### 1. Red

Command:

```powershell
cmd /c npm test -- ReviewStage.test.tsx
```

Result:

- falha reproduzida em `refreshes the remote page and reconciles selection after spawned retry succeeds`
- motivo: múltiplos elementos com texto `Motor local`

### 2. Investigação adicional

Command:

```powershell
cmd /c npm run build
```

Result:

- falha de TypeScript em `desktop/src/features/review/ReviewStage.tsx`
- erros:
  - `TS2554: Expected 1 arguments, but got 0`
  - `TS2322: Type 'undefined' is not assignable to type 'RetryRun'`

### 3. Green

Mudanças aplicadas:

- `desktop/src/features/review/ReviewStage.test.tsx`
  - importei `within`
  - restringi a asserção de `Motor local` ao `table`
  - troquei a checagem dos contadores para regex, preservando a validação da atualização remota
- `desktop/src/features/review/ReviewStage.tsx`
  - corrigi o tipo do ref para `useRef<RetryRun | undefined>(undefined)`

### 4. Fresh verification

Command:

```powershell
cmd /c npm test -- ReviewStage.test.tsx
```

Result:

- PASS
- `10 tests`

Command:

```powershell
cmd /c npm test -- App.test.tsx
```

Result:

- PASS
- `2 tests`

Command:

```powershell
cmd /c npm run lint
```

Result:

- PASS

Command:

```powershell
cmd /c npm run build
```

Result:

- PASS
- Vite production build concluído com sucesso

## Files Included

- `desktop/src/features/review/ReviewStage.tsx`
- `desktop/src/features/review/ReviewStage.test.tsx`
- `.superpowers/sdd/2026-08-31-task-10-review-apply/task-3-report.md`

## Notes

- Não alterei `App.tsx` nem `fluent-night.css` porque esta rodada não exigiu mudanças nelas.
- Não inclui arquivos não relacionados já presentes no working tree (`graphify-out/`, `desktop/src-tauri/tauri.dev-1421.json`, `docs/superpowers/plans/2026-08-31-task-11-integration-persistence.md`).

## Round 2

Scope: cobrir os dois gaps apontados na revisão independente sem ampliar o comportamento de produção além do que um teste falho exigisse.

### Added tests

- `restores selection and retry focus when a spawned retry finishes as cancelled`
  - cobre evento pós-spawn `finished` com `outcome: "cancelled"`
  - valida restauração de seleção, mensagem segura de cancelamento e foco de volta no botão de retry
- `supports practical keyboard activation for sorting pagination preview and focus return`
  - cobre ativação por teclado para ordenação, paginação e prévia
  - valida retorno de foco ao fechar a prévia

### Red/Green log

Command:

```powershell
cmd /c npm test -- ReviewStage.test.tsx
```

Result:

- PASS
- `12 tests`
- observação: os dois novos testes passaram imediatamente contra o comportamento atual; por isso não houve mudança em produção nesta rodada

### Fresh verification

Command:

```powershell
cmd /c npm run lint
```

Result:

- PASS

### Files touched in round 2

- `desktop/src/features/review/ReviewStage.test.tsx`
- `.superpowers/sdd/2026-08-31-task-10-review-apply/task-3-report.md`
