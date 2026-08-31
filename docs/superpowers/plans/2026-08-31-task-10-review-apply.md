# Task 10 — Revisar, Aplicar e Restaurar Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Entregar revisão remota e segura de relatórios, retry de itens elegíveis e fluxos acessíveis de apply/restore com confirmação dupla.

**Architecture:** O Rust permanece a fronteira de segurança: resolve somente IDs registrados, calcula os dados remotos da revisão, produz prévias limitadas e converte seleção autorizada em argumentos do sidecar. React consome DTOs tipados e envia apenas IDs e tokens opacos; a tabela TanStack é inteiramente controlada pelo servidor Rust. Apply e restore reutilizam o snapshot/autorizações de uso único já existentes.

**Tech Stack:** Rust/Tauri 2, React 19, TypeScript, TanStack Table v8, Radix Dialog, Vitest/Testing Library e Python stdlib sidecar.

**Spec:** `docs/superpowers/specs/2026-08-31-task-10-review-apply-design.md`

## Global Constraints

- Toda varredura e todos os testes de smoke permanecem somente leitura para jogos reais; testes usam fixtures temporárias.
- O frontend nunca envia caminho arbitrário nem a flag Python `--i-approve-write-game-files`.
- `open_artifact`/prévia consome somente `artifactId` registrado, retorna conteúdo textual limitado e não injeta HTML.
- Retry aceita exclusivamente linhas selecionadas com status `failed` ou `needs_review`.
- Apply/restore exigem resumo selado, dois diálogos e token opaco de uso único; mutação de entrada invalida a autorização.
- Erros de validação preservam diálogo, seleção e artefatos auditáveis; conteúdo e mensagens usam texto além de cor.
- Não implementar persistência entre reinícios, E2E completo ou instalador NSIS.

---

### Task 1: Fechar os contratos seguros de revisão e retry

**Files:**
- Modify: `desktop/src-tauri/src/reports.rs`
- Modify: `desktop/src-tauri/src/contracts.rs`
- Modify: `desktop/src-tauri/src/commands/args.rs`
- Modify: `desktop/src-tauri/src/commands/mod.rs`
- Modify: `desktop/src-tauri/src/lib.rs`
- Modify: `translation_reference/scripts/translate_game_text.py`
- Test: testes unitários nos módulos Rust acima e `translation_reference/tests/test_retry_selection.py`

**Interfaces:**
- Produzir `ReviewPage { rows, counts, total, page, page_size, total_pages, report_artifact_id }`, com `counts` anterior a filtro/paginação.
- Substituir o pedido de retry de caminhos por `RetrySelectionRequest { project_id, report_artifact_id, item_ids }`; Rust resolve os dados registrados e repassa IDs validados ao sidecar.
- Adicionar `preview_artifact(artifact_id) -> ArtifactPreview { artifact_id, content, truncated }`; nunca aceitar caminho.

- [ ] **Step 1: Escrever testes Rust que falhem** para contadores invariantes a filtro/página, ordenação numérica, prévia por ID e rejeição de caminhos/ID não registrado/hash alterado.
- [ ] **Step 2: Executar os testes unitários Rust focalizados** e confirmar falha por DTO/comando ausente ou comportamento atual.
- [ ] **Step 3: Escrever testes Python que falhem** para retry receber e validar uma lista não vazia de IDs, ignorando/recusando IDs fora do relatório e mantendo apenas `failed`/`needs_review`.
- [ ] **Step 4: Implementar o mínimo**: calcular contadores antes da filtragem, registrar/ler prévia UTF-8 limitada e segura, resolver `projectId + reportArtifactId` dentro do Rust e serializar a seleção para o sidecar sem path controlado pela UI.
- [ ] **Step 5: Executar** `cargo test` nos módulos afetados e `python -m pytest translation_reference/tests/test_retry_selection.py -q`; confirmar verde antes de commit.
- [ ] **Step 6: Commit** com mensagem `feat: secure review contracts and selected retry`.

### Task 2: Expor os contratos tipados e estado seguro ao React

**Files:**
- Modify: `desktop/src/domain/contracts.ts`
- Modify: `desktop/src/ipc/client.ts`
- Modify: `desktop/src/ipc/client.test.ts`
- Modify: `desktop/src/state/workflow.tsx`
- Modify: `desktop/src/state/workflow.test.tsx`

**Interfaces:**
- Consumir `ReviewPage.counts`, `ArtifactPreview`, `RetrySelectionRequest` e `startSelectedRetry`.
- Guardar somente `projectId`, IDs de artefatos registrados e metadados de saída necessários para habilitar Revisar/Aplicar.
- `applyTranslation` e `restoreBackup` recebem unicamente `authorizationToken` mais o canal de eventos.

- [ ] **Step 1: Escrever testes TypeScript que falhem** verificando os payloads IPC: preview com `{ artifactId }`, retry com IDs, e apply/restore sem caminhos/flag de escrita.
- [ ] **Step 2: Executar** `npm test -- client.test.ts workflow.test.tsx` e confirmar falha esperada.
- [ ] **Step 3: Implementar os DTOs, wrappers IPC e ações mínimas do reducer**, sem ampliar o estado com paths de jogo arbitrários.
- [ ] **Step 4: Reexecutar os testes focalizados** e confirmar que eventos de job preservam o estado visível após spawn.
- [ ] **Step 5: Commit** com mensagem `feat: expose secure review and apply ipc contracts`.

### Task 3: Entregar a etapa Revisar acessível

**Files:**
- Create: `desktop/src/features/review/ReviewStage.tsx`
- Create: `desktop/src/features/review/ReviewStage.test.tsx`
- Modify: `desktop/src/App.tsx`
- Modify: `desktop/src/styles/fluent-night.css`

**Interfaces:**
- `ReviewStage` usa `loadReview`, `previewArtifact` e `startSelectedRetry`; tabela controlada com `manualPagination`, `manualSorting`, `manualFiltering` e `rowCount`.
- Seleção é limitada a `failed`/`needs_review`, preservada após erro e reinicializada de modo explícito ao mudar filtro/página.

- [ ] **Step 1: Escrever testes que falhem** para contadores, filtro remoto, toggle de ordenação, linha numérica, paginação, seleção/retry elegível e prévia chamada só com `artifactId`.
- [ ] **Step 2: Executar** `npm test -- ReviewStage.test.tsx` e confirmar falha antes do componente.
- [ ] **Step 3: Implementar a tabela headless semântica** com `<table>`, controles de filtro/página fora da área rolável e headers/controles visíveis; renderizar texto puro para origem, tradução, notas e prévia.
- [ ] **Step 4: Implementar retry e estados de erro** sem fechar/remover a seleção em falha; refletir `JobEvent` no workflow.
- [ ] **Step 5: Reexecutar o teste focalizado** e testar teclado/foco através do Testing Library.
- [ ] **Step 6: Commit** com mensagem `feat: add accessible review stage`.

### Task 4: Entregar Aplicar e Restaurar com confirmação dupla

**Files:**
- Create: `desktop/src/features/apply/ApplyStage.tsx`
- Create: `desktop/src/features/apply/ApplyStage.test.tsx`
- Modify: `desktop/src/components/ConfirmDialog.tsx`
- Modify: `desktop/src/components/ConfirmDialog.test.tsx`
- Modify: `desktop/src/App.tsx`
- Modify: `desktop/src/styles/fluent-night.css`

**Interfaces:**
- Primeiro diálogo exibe `ApplySummary` ou `RestoreSummary`; segundo exige confirmação explícita de destino e manda `{ confirmationToken, summaryHash }`.
- A chamada de spawn recebe somente o token opaco resultante; restore usa último artefato autorizado ou ID registrado.

- [ ] **Step 1: Escrever testes que falhem** para ambos os diálogos, Escape antes do envio, trap/devolução de foco, erro que preserva diálogo e seleção, token opaco de uso único e caso “sem manifesto”.
- [ ] **Step 2: Executar** `npm test -- ApplyStage.test.tsx ConfirmDialog.test.tsx` e confirmar falha esperada.
- [ ] **Step 3: Tornar `ConfirmDialog` controlado** com estado busy/erro, foco restaurado ao trigger e fechamento por Escape somente antes do envio.
- [ ] **Step 4: Implementar `ApplyStage`**: separar visualmente Aplicar de Restaurar, mostrar resumo textual/hash/arquivos, chamar prepare → confirm → spawn e manter o job na tela.
- [ ] **Step 5: Reexecutar os testes focalizados** e confirmar os caminhos de cancelamento, falha e sucesso.
- [ ] **Step 6: Commit** com mensagem `feat: add confirmed apply and restore stage`.

### Task 5: Integração, compatibilidade e verificação final

**Files:**
- Modify: somente correções encontradas pelos testes/revisões das tasks anteriores
- Test: suítes React, Rust e Python relevantes

- [ ] **Step 1: Executar a bateria TypeScript**: `npm test -- --run`, `npm run lint`, `npm run build` dentro de `desktop`.
- [ ] **Step 2: Executar a bateria Rust**: `cargo test` em `desktop/src-tauri`.
- [ ] **Step 3: Executar os testes Python de apply/restore e retry**: `python -m pytest translation_reference/tests/test_apply_restore.py translation_reference/tests/test_apply_manifest_migration.py translation_reference/tests/test_retry_selection.py -q`.
- [ ] **Step 4: Revisar o diff contra a especificação**, confirmando ausência de flag de escrita e que nenhum teste aponta para jogo real.
- [ ] **Step 5: Corrigir somente achados da revisão, reexecutar os comandos afetados e commit** com mensagem `test: verify task 10 review apply flows`.
