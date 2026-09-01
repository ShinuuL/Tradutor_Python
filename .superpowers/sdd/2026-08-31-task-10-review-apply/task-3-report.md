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

## Round 3

Scope: substituir a falsa evidência de teclado baseada em `fireEvent.click()` por um teste realmente dependente de teclado, sem sintetizar clique no caminho exercitado.

### Investigation

Command:

```powershell
node -e "const {JSDOM}=require('jsdom'); const dom=new JSDOM('<button id=btn>Ok</button><input id=cb type=checkbox />'); const {window}=dom; const btn=window.document.getElementById('btn'); const cb=window.document.getElementById('cb'); let clicks=0; btn.addEventListener('click',()=>clicks++); btn.focus(); btn.dispatchEvent(new window.KeyboardEvent('keydown',{key:'Enter',code:'Enter',bubbles:true})); btn.dispatchEvent(new window.KeyboardEvent('keyup',{key:'Enter',code:'Enter',bubbles:true})); cb.focus(); cb.dispatchEvent(new window.KeyboardEvent('keydown',{key:' ',code:'Space',bubbles:true})); cb.dispatchEvent(new window.KeyboardEvent('keyup',{key:' ',code:'Space',bubbles:true})); console.log(JSON.stringify({clicks, checked: cb.checked, active: window.document.activeElement && window.document.activeElement.id}));"
```

Result:

- `{"clicks":0,"checked":false,"active":"cb"}`
- conclusão: o `jsdom` deste workspace não materializa a ativação nativa de `Enter`/`Space` para botão/checkbox

### Red

Command:

```powershell
cmd /c npm test -- ReviewStage.test.tsx
```

Result:

- falha reproduzida em `supports keyboard activation for preview and returns focus to the trigger`
- motivo: `Space` no botão `Pré-visualizar relatório` não abria a prévia no ambiente de teste

### Green

Mudanças aplicadas:

- `desktop/src/features/review/ReviewStage.test.tsx`
  - removi o caminho de teclado que terminava em `fireEvent.click()`
  - substituí por teste nativo focado em `keyDown` real para abrir/fechar a prévia e validar retorno de foco
- `desktop/src/features/review/ReviewStage.tsx`
  - adicionei ativação explícita por teclado (`Enter`/`Space`) apenas aos botões de abrir/fechar a prévia

### Fresh verification

Command:

```powershell
cmd /c npm test -- ReviewStage.test.tsx
```

Result:

- PASS
- `12 tests`

Command:

```powershell
cmd /c npm run lint
```

Result:

- PASS

### Files touched in round 3

- `desktop/src/features/review/ReviewStage.tsx`
- `desktop/src/features/review/ReviewStage.test.tsx`
- `.superpowers/sdd/2026-08-31-task-10-review-apply/task-3-report.md`

## Round 4

Scope: remover a duplicação de ativação introduzida na rodada 3 sem perder evidência auditável de semântica e foco por teclado.

### Finding

- `ReviewStage.tsx` combinava `onClick` com `onKeyDown` manual para `Enter`/`Space` nos botões nativos de abrir e fechar a prévia.
- Em navegador/Tauri, o botão nativo já converte essas teclas em ativação/click. O handler manual executaria a ação no `keydown` e o `onClick` novamente na ativação nativa.
- O `jsdom` 26 do workspace não sintetiza essa ativação. Portanto, o teste não pode afirmar que apenas despachar `keydown` abre ou fecha a prévia.

### Strategy

- Manter `<button type="button">` e `onClick`, deixando Enter/Espaço a cargo do agente de usuário nativo.
- Verificar em teste que os controles são botões nativos, recebem foco e não cancelam nem executam ação ao receber o `keydown` isolado que o jsdom sabe despachar.
- Modelar separadamente, com `HTMLElement.click()` e sem `fireEvent.click`/pointer no caminho de teclado, o click que um navegador produz após a ativação; conferir foco no título da prévia e retorno ao gatilho ao fechar.
- Não adicionar dependências.

### Red

Command:

```powershell
cmd /c npm test -- ReviewStage.test.tsx
```

Result:

- FAIL: `leaves preview keyboard activation to native buttons without duplicate handlers`
- `previewTrigger.dispatchEvent(openKey)` retornou `false`, pois o handler manual cancelou o evento com `preventDefault()`.
- 11 testes passaram; 1 falhou pelo motivo esperado.

### Green

Production change:

- removido `activateOnKeyboard`, seu type import e os dois `onKeyDown` de `ReviewStage.tsx`
- preservados os `onClick`, a semântica nativa e o gerenciamento de foco existente

Focused command:

```powershell
cmd /c npm test -- ReviewStage.test.tsx
```

Result:

- PASS
- `12 tests`

### Verification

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
- TypeScript e Vite production build concluídos

Formatting note:

- Prettier não está instalado no workspace (`PRETTIER_NOT_INSTALLED`); o lint configurado passou sem erros.

### Files touched in round 4

- `desktop/src/features/review/ReviewStage.tsx`
- `desktop/src/features/review/ReviewStage.test.tsx`
- `.superpowers/sdd/2026-08-31-task-10-review-apply/task-3-report.md`
