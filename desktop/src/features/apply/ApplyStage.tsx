import { useEffect, useRef, useState } from "react";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import type { ApplySummary, JobEvent, RestoreSummary } from "../../domain/contracts";
import {
  applyTranslation,
  confirmApply,
  confirmRestore,
  latestManifestArtifact,
  prepareApply,
  prepareRestore,
  restoreBackup,
} from "../../ipc/client";
import { useWorkflow } from "../../state/workflow";

type OperationKind = "apply" | "restore";

const authorizationError = "A autorização não foi concluída. Volte e gere um novo resumo.";

function ApplySummaryDetails({ summary }: { summary: ApplySummary }) {
  return (
    <div className="operation-summary">
      <dl>
        <div><dt>Origem registrada</dt><dd><code>{summary.translatedDir}</code></dd></div>
        <div><dt>Destino confirmado</dt><dd><code>{summary.gameRoot}</code></dd></div>
        <div><dt>Manifesto previsto</dt><dd><code>{summary.manifestPath}</code></dd></div>
        <div><dt>Hash do resumo</dt><dd><code>{summary.summaryHash}</code></dd></div>
      </dl>
      <p><strong>{summary.affectedFiles.length}</strong> {summary.affectedFiles.length === 1 ? "arquivo será alterado" : "arquivos serão alterados"}:</p>
      <ul className="affected-files" aria-label="Arquivos afetados pela aplicação">
        {summary.affectedFiles.map((file) => (
          <li key={file.artifactId}>
            <code>{file.relativePath}</code>
            <span>SHA-256: {file.sha256}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function RestoreSummaryDetails({ summary }: { summary: RestoreSummary }) {
  return (
    <div className="operation-summary">
      <dl>
        <div><dt>Manifesto registrado</dt><dd><code>{summary.manifestArtifactId}</code></dd></div>
        <div><dt>Destino do manifesto</dt><dd><code>{summary.manifestPath}</code></dd></div>
        <div><dt>Raiz real de restauração</dt><dd><code>{summary.gameRoot}</code></dd></div>
        <div><dt>Entradas verificadas</dt><dd>{summary.entryCount} {summary.entryCount === 1 ? "arquivo" : "arquivos"}</dd></div>
        <div><dt>Hash do resumo</dt><dd><code>{summary.summaryHash}</code></dd></div>
      </dl>
    </div>
  );
}

export function ApplyStage() {
  const { state, dispatch } = useWorkflow();
  const [selectedGameRoot, setSelectedGameRoot] = useState(state.prepare.roots[0] ?? "");
  const [applySummary, setApplySummary] = useState<ApplySummary>();
  const [restoreSummary, setRestoreSummary] = useState<RestoreSummary>();
  const [applyReviewOpen, setApplyReviewOpen] = useState(false);
  const [applyConfirmOpen, setApplyConfirmOpen] = useState(false);
  const [restoreReviewOpen, setRestoreReviewOpen] = useState(false);
  const [restoreConfirmOpen, setRestoreConfirmOpen] = useState(false);
  const [applyConfirmed, setApplyConfirmed] = useState(false);
  const [restoreConfirmed, setRestoreConfirmed] = useState(false);
  const [preparing, setPreparing] = useState<OperationKind>();
  const [submitting, setSubmitting] = useState<OperationKind>();
  const [submitted, setSubmitted] = useState<OperationKind>();
  const [stageError, setStageError] = useState<string>();
  const [applyError, setApplyError] = useState<string>();
  const [restoreError, setRestoreError] = useState<string>();
  const applySubmission = useRef(false);
  const restoreSubmission = useRef(false);
  const applyTriggerRef = useRef<HTMLButtonElement>(null);
  const restoreTriggerRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!selectedGameRoot && state.prepare.roots[0]) {
      setSelectedGameRoot(state.prepare.roots[0]);
    }
  }, [selectedGameRoot, state.prepare.roots]);

  const onJobEvent = (event: JobEvent) => {
    if (event.event === "started") dispatch({ type: "jobStarted", jobId: event.jobId, operation: event.operation });
    if (event.event === "progress") dispatch({ type: "jobProgressed", jobId: event.jobId, completed: event.completed, total: event.total });
    if (event.event === "artifact") dispatch({ type: "jobArtifacted", jobId: event.jobId, kind: event.kind, path: event.path });
    if (event.event === "log") dispatch({ type: "jobEventLogged", jobId: event.jobId, level: event.level, message: event.message });
    if (event.event === "error") dispatch({ type: "jobFailed", jobId: event.jobId, message: "A operação não foi concluída. Os artefatos auditáveis foram preservados.", recoverable: true });
    if (event.event === "finished") dispatch({ type: "jobFinished", jobId: event.jobId, outcome: event.outcome });
  };

  const invalidateApplySummary = (gameRoot: string) => {
    setSelectedGameRoot(gameRoot);
    setApplySummary(undefined);
    setApplyConfirmed(false);
    setApplyError(undefined);
    setSubmitted((current) => current === "apply" ? undefined : current);
  };

  const prepareApplyReview = async (open: boolean) => {
    if (!open) {
      setApplyReviewOpen(false);
      return;
    }
    if (!state.translate.outputDir || !selectedGameRoot) return;
    setPreparing("apply");
    setStageError(undefined);
    setApplyError(undefined);
    setApplyConfirmed(false);
    setSubmitted((current) => current === "apply" ? undefined : current);
    try {
      const summary = await prepareApply({
        translatedDir: state.translate.outputDir,
        gameRoot: selectedGameRoot,
      });
      if (!summary.confirmationToken) throw new Error("missing confirmation token");
      setApplySummary(summary);
      setApplyReviewOpen(true);
    } catch {
      setStageError("Não foi possível gerar o resumo selado. Verifique o projeto registrado e tente novamente.");
      requestAnimationFrame(() => applyTriggerRef.current?.focus());
    } finally {
      setPreparing(undefined);
    }
  };

  const prepareRestoreReview = async (open: boolean) => {
    if (!open) {
      setRestoreReviewOpen(false);
      return;
    }
    setPreparing("restore");
    setStageError(undefined);
    setRestoreError(undefined);
    setRestoreConfirmed(false);
    setSubmitted((current) => current === "restore" ? undefined : current);
    try {
      let manifestArtifactId: string;
      try {
        manifestArtifactId = await latestManifestArtifact();
      } catch {
        setStageError("Nenhum manifesto autorizado está disponível para restauração.");
        requestAnimationFrame(() => restoreTriggerRef.current?.focus());
        return;
      }
      try {
        const summary = await prepareRestore({ manifestArtifactId });
        if (!summary.confirmationToken) throw new Error("missing confirmation token");
        setRestoreSummary(summary);
        setRestoreReviewOpen(true);
      } catch {
        setStageError("O manifesto autorizado não pôde ser validado. Não restaure; execute uma nova aplicação para gerar outro manifesto.");
        requestAnimationFrame(() => restoreTriggerRef.current?.focus());
      }
    } finally {
      setPreparing(undefined);
    }
  };

  const advanceApply = () => {
    setApplyReviewOpen(false);
    requestAnimationFrame(() => setApplyConfirmOpen(true));
  };

  const advanceRestore = () => {
    setRestoreReviewOpen(false);
    requestAnimationFrame(() => setRestoreConfirmOpen(true));
  };

  const submitApply = async () => {
    if (!applySummary?.confirmationToken || !applyConfirmed || applySubmission.current) return;
    applySubmission.current = true;
    setSubmitting("apply");
    setSubmitted("apply");
    setApplyError(undefined);
    try {
      const authorization = await confirmApply({
        confirmationToken: applySummary.confirmationToken,
        summaryHash: applySummary.summaryHash,
      });
      const jobId = await applyTranslation(authorization.authorizationToken, onJobEvent);
      dispatch({ type: "jobStarted", jobId, operation: "apply" });
      setApplyConfirmOpen(false);
    } catch {
      setApplyError(authorizationError);
    } finally {
      setSubmitting(undefined);
      applySubmission.current = false;
    }
  };

  const submitRestore = async () => {
    if (!restoreSummary?.confirmationToken || !restoreConfirmed || restoreSubmission.current) return;
    restoreSubmission.current = true;
    setSubmitting("restore");
    setSubmitted("restore");
    setRestoreError(undefined);
    try {
      const authorization = await confirmRestore({
        confirmationToken: restoreSummary.confirmationToken,
        summaryHash: restoreSummary.summaryHash,
      });
      const jobId = await restoreBackup(authorization.authorizationToken, onJobEvent);
      dispatch({ type: "jobStarted", jobId, operation: "restore" });
      setRestoreConfirmOpen(false);
    } catch {
      setRestoreError(authorizationError);
    } finally {
      setSubmitting(undefined);
      restoreSubmission.current = false;
    }
  };

  const relevantJob = state.job && (state.job.operation === "apply" || state.job.operation === "restore")
    ? state.job
    : undefined;
  const jobState = relevantJob?.outcome === "succeeded"
    ? "concluído"
    : relevantJob?.outcome === "cancelled"
      ? "cancelado"
      : relevantJob?.outcome === "failed"
        ? "falhou"
        : "em andamento";
  const operationBlocked = state.status === "running" || Boolean(preparing || submitting);

  return (
    <section className="apply-stage" aria-labelledby="apply-stage-title">
      <header className="apply-heading">
        <p className="eyebrow">Escrita protegida</p>
        <h2 id="apply-stage-title">Aplicar e restaurar</h2>
        <p>Revise o resumo selado e confirme o destino antes de qualquer alteração.</p>
      </header>

      {stageError && <p className="operation-alert" role="alert">{stageError}</p>}

      <div className="operation-grid">
        <article className="operation-card operation-card--apply">
          <div>
            <p className="operation-marker" aria-hidden="true">→</p>
            <h3>Aplicar tradução</h3>
            <p>Usa a saída gerenciada da tradução e cria backup e manifesto antes da escrita.</p>
          </div>
          <label className="operation-field">
            Destino registrado
            <select
              value={selectedGameRoot}
              onChange={(event) => invalidateApplySummary(event.target.value)}
              disabled={operationBlocked}
            >
              {state.prepare.roots.map((root) => <option key={root} value={root}>{root}</option>)}
            </select>
          </label>
          <p className="operation-source">Origem gerenciada: <code>{state.translate.outputDir || "Indisponível"}</code></p>
          <ConfirmDialog
            open={applyReviewOpen}
            onOpenChange={(open) => void prepareApplyReview(open)}
            triggerLabel={preparing === "apply" ? "Preparando resumo…" : "Revisar aplicação"}
            triggerDisabled={operationBlocked || !selectedGameRoot || !state.translate.outputDir}
            triggerRef={applyTriggerRef}
            title="Revisar aplicação da tradução"
            description="Este é o resumo selado que será vinculado à autorização."
            confirmLabel="Confirmar destino"
            onConfirm={advanceApply}
          >
            {applySummary && <ApplySummaryDetails summary={applySummary} />}
          </ConfirmDialog>
        </article>

        <article className="operation-card operation-card--restore">
          <div>
            <p className="operation-marker" aria-hidden="true">↶</p>
            <h3>Restaurar backup</h3>
            <p>Restaura somente pelo último manifesto registrado e validado pelo aplicativo.</p>
          </div>
          <p className="operation-warning"><strong>Ação de recuperação.</strong> Revise o manifesto e o destino novamente.</p>
          <ConfirmDialog
            open={restoreReviewOpen}
            onOpenChange={(open) => void prepareRestoreReview(open)}
            triggerLabel={preparing === "restore" ? "Buscando manifesto…" : "Revisar restauração"}
            triggerDisabled={operationBlocked}
            triggerRef={restoreTriggerRef}
            title="Revisar restauração do backup"
            description="Somente o manifesto registrado mais recente será usado."
            confirmLabel="Confirmar restauração"
            onConfirm={advanceRestore}
          >
            {restoreSummary && <RestoreSummaryDetails summary={restoreSummary} />}
          </ConfirmDialog>
        </article>
      </div>

      {applySummary && (
        <ConfirmDialog
          open={applyConfirmOpen}
          onOpenChange={setApplyConfirmOpen}
          restoreFocusRef={applyTriggerRef}
          title="Confirmar destino da aplicação"
          description="Repita a confirmação explícita do destino para consumir esta autorização uma única vez."
          confirmLabel="Aplicar tradução"
          busy={submitting === "apply"}
          error={applyError}
          submitted={submitted === "apply"}
          confirmDisabled={!applyConfirmed}
          onConfirm={() => void submitApply()}
        >
          <ApplySummaryDetails summary={applySummary} />
          <label className="destination-confirmation">
            <input
              type="checkbox"
              checked={applyConfirmed}
              onChange={(event) => setApplyConfirmed(event.target.checked)}
              disabled={submitting === "apply"}
            />
            Confirmo que o destino é {applySummary.gameRoot}
          </label>
        </ConfirmDialog>
      )}

      {restoreSummary && (
        <ConfirmDialog
          open={restoreConfirmOpen}
          onOpenChange={setRestoreConfirmOpen}
          restoreFocusRef={restoreTriggerRef}
          title="Confirmar destino da restauração"
          description="Confirme explicitamente o destino vinculado ao manifesto antes de restaurar."
          confirmLabel="Restaurar backup"
          busy={submitting === "restore"}
          error={restoreError}
          submitted={submitted === "restore"}
          confirmDisabled={!restoreConfirmed}
          onConfirm={() => void submitRestore()}
        >
          <RestoreSummaryDetails summary={restoreSummary} />
          <label className="destination-confirmation">
            <input
              type="checkbox"
              checked={restoreConfirmed}
              onChange={(event) => setRestoreConfirmed(event.target.checked)}
              disabled={submitting === "restore"}
            />
            Confirmo que a restauração gravará em {restoreSummary.gameRoot}
          </label>
        </ConfirmDialog>
      )}

      {relevantJob && (
        <section className="operation-job" aria-labelledby="operation-job-title">
          <h3 id="operation-job-title">Operação preservada</h3>
          <p role="status">Job {relevantJob.id}: {jobState}.</p>
          {state.artifacts.length > 0 && (
            <ul aria-label="Artefatos auditáveis da operação">
              {state.artifacts.map((artifact, index) => (
                <li key={`${artifact.kind}-${artifact.path}-${index}`}><strong>{artifact.kind}:</strong> <code>{artifact.path}</code></li>
              ))}
            </ul>
          )}
        </section>
      )}
    </section>
  );
}
