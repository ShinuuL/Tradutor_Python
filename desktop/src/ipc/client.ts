import { Channel, invoke } from "@tauri-apps/api/core";
import type {
  ApplyAuthorization,
  AdapterDetection,
  ArtifactPreview,
  EngineDiscovery,
  ExistingTranslationLink,
  ExistingTranslationLinkRequest,
  PrepareApplyRequest,
  ApplySummary,
  CancelResult,
  ConfirmationRequest,
  HistoryPageRequest,
  ImportTranslationMemoryRequest,
  ImportTranslationMemoryResult,
  JobEvent,
  JobHistoryPage,
  LowCostRequest,
  ManagedJobStart,
  NoTokensRequest,
  PrepareRestoreRequest,
  PersistenceHydration,
  RecentProjectReference,
  RestoreSummary,
  RetrySelectionRequest,
  ReapplyReportRequest,
  ReviewPage,
  ReviewRequest,
  ScanRequest,
  SafeCommandError,
  SafePreferences,
  SafeValidationIssue,
  TranslationRequest,
} from "../domain/contracts";

export type JobEventHandler = (event: JobEvent) => void;

export class AppError extends Error {
  validationIssue?: SafeValidationIssue;

  constructor(payload: SafeCommandError = { message: "Não foi possível concluir a operação." }) {
    super(payload.message || "Não foi possível concluir a operação.");
    this.name = "AppError";
    this.validationIssue = payload.validationIssue;
  }
}

function isSafeValidationIssue(value: unknown): value is SafeValidationIssue {
  if (!value || typeof value !== "object") return false;
  const candidate = value as Record<string, unknown>;
  return typeof candidate.rule === "string"
    && typeof candidate.nextAction === "string"
    && (candidate.fileIdentifier === undefined || typeof candidate.fileIdentifier === "string");
}

function safeCommandErrorFrom(error: unknown): SafeCommandError | undefined {
  if (!error || typeof error !== "object") return undefined;
  const candidate = error as Record<string, unknown>;
  if (typeof candidate.message !== "string") return undefined;
  if (candidate.validationIssue !== undefined && !isSafeValidationIssue(candidate.validationIssue)) {
    return undefined;
  }
  return {
    message: candidate.message,
    validationIssue: candidate.validationIssue,
  };
}

function appError(error: unknown): AppError {
  const details = error instanceof Error
    ? error.message
    : typeof error === "string"
      ? error
      : JSON.stringify(error);
  console.error("Tauri IPC error", details);
  return new AppError(safeCommandErrorFrom(error));
}

function channelFor(onEvent: JobEventHandler): Channel<JobEvent> {
  const channel = new Channel<JobEvent>();
  channel.onmessage = onEvent;
  return channel;
}

export async function startScan(request: ScanRequest, onEvent: JobEventHandler): Promise<string> {
  return invoke<string>("start_scan", { request, channel: channelFor(onEvent) }).catch((error) => { throw appError(error); });
}

export async function startTranslation(request: TranslationRequest, onEvent: JobEventHandler): Promise<ManagedJobStart> {
  return invoke<ManagedJobStart>("start_translation", { request, channel: channelFor(onEvent) }).catch((error) => { throw appError(error); });
}

export async function startSelectedRetry(request: RetrySelectionRequest, onEvent: JobEventHandler): Promise<string> {
  return invoke<string>("start_selected_retry", { request, channel: channelFor(onEvent) }).catch((error) => { throw appError(error); });
}

export async function startReapplyReport(request: ReapplyReportRequest, onEvent: JobEventHandler): Promise<string> {
  return invoke<string>("start_reapply_report", { request, channel: channelFor(onEvent) }).catch((error) => { throw appError(error); });
}

export async function startNoTokens(request: NoTokensRequest, onEvent: JobEventHandler): Promise<ManagedJobStart> {
  const safeRequest: NoTokensRequest = {
    scanJsonl: request.scanJsonl,
    outputDir: request.outputDir,
    engineName: request.engineName,
  };
  return invoke<ManagedJobStart>("start_no_tokens", { request: safeRequest, channel: channelFor(onEvent) }).catch((error) => { throw appError(error); });
}

export async function startLowCost(request: LowCostRequest, onEvent: JobEventHandler): Promise<ManagedJobStart> {
  const safeRequest: LowCostRequest = {
    scanJsonl: request.scanJsonl,
    outputDir: request.outputDir,
    chunkSize: request.chunkSize,
    threshold: request.threshold,
    ...(request.engineUrl ? { engineUrl: request.engineUrl } : {}),
    ...(request.engineModel ? { engineModel: request.engineModel } : {}),
  };
  return invoke<ManagedJobStart>("start_low_cost", { request: safeRequest, channel: channelFor(onEvent) }).catch((error) => { throw appError(error); });
}

export async function cancelJob(jobId: string): Promise<CancelResult> {
  return invoke<CancelResult>("cancel_job", { jobId }).catch((error) => { throw appError(error); });
}

export async function detectAdapter(root: string): Promise<AdapterDetection> {
  return invoke<AdapterDetection>("detect_adapter", { root }).catch((error) => { throw appError(error); });
}

export async function discoverModels(engineUrl?: string): Promise<EngineDiscovery> {
  return invoke<EngineDiscovery>("discover_models", engineUrl ? { engineUrl } : {})
    .catch((error) => { throw appError(error); });
}

export async function loadReview(request: ReviewRequest): Promise<ReviewPage> {
  return invoke<ReviewPage>("load_review", { request }).catch((error) => { throw appError(error); });
}

export async function linkExistingTranslation(
  request: ExistingTranslationLinkRequest,
): Promise<ExistingTranslationLink> {
  const safeRequest: ExistingTranslationLinkRequest = {
    translatedDir: request.translatedDir,
    ...(request.scanJsonl ? { scanJsonl: request.scanJsonl } : {}),
  };
  return invoke<ExistingTranslationLink>("link_existing_translation", { request: safeRequest })
    .catch((error) => { throw appError(error); });
}

export async function prepareApply(request: PrepareApplyRequest): Promise<ApplySummary> {
  return invoke<ApplySummary>("prepare_apply", { request }).catch((error) => { throw appError(error); });
}

export async function confirmApply(request: ConfirmationRequest): Promise<ApplyAuthorization> {
  return invoke<ApplyAuthorization>("confirm_apply", { request }).catch((error) => { throw appError(error); });
}

export async function applyTranslation(authorizationToken: string, onEvent: JobEventHandler): Promise<string> {
  return invoke<string>("apply_translation", { authorizationToken, channel: channelFor(onEvent) }).catch((error) => { throw appError(error); });
}

export async function prepareRestore(request: PrepareRestoreRequest): Promise<RestoreSummary> {
  return invoke<RestoreSummary>("prepare_restore", { request }).catch((error) => { throw appError(error); });
}

export async function confirmRestore(request: ConfirmationRequest): Promise<ApplyAuthorization> {
  return invoke<ApplyAuthorization>("confirm_restore", { request }).catch((error) => { throw appError(error); });
}

export async function restoreBackup(authorizationToken: string, onEvent: JobEventHandler): Promise<string> {
  return invoke<string>("restore_backup", { authorizationToken, channel: channelFor(onEvent) }).catch((error) => { throw appError(error); });
}

export async function latestManifestArtifact(): Promise<string> {
  return invoke<string>("latest_manifest_artifact").catch((error) => { throw appError(error); });
}

export async function previewArtifact(artifactId: string): Promise<ArtifactPreview> {
  return invoke<ArtifactPreview>("preview_artifact", { artifactId }).catch((error) => { throw appError(error); });
}

export async function openArtifact(artifactId: string): Promise<void> {
  return invoke<void>("open_artifact", { artifactId }).catch((error) => { throw appError(error); });
}

export async function importTm(request: ImportTranslationMemoryRequest): Promise<ImportTranslationMemoryResult> {
  return invoke<ImportTranslationMemoryResult>("import_tm", { request }).catch((error) => { throw appError(error); });
}

export async function loadPersistedState(): Promise<PersistenceHydration> {
  return invoke<PersistenceHydration>("load_persisted_state").catch((error) => { throw appError(error); });
}

export async function savePreferences(preferences: SafePreferences): Promise<PersistenceHydration> {
  return invoke<PersistenceHydration>("save_preferences", { preferences }).catch((error) => { throw appError(error); });
}

export async function registerRecentProject(project: RecentProjectReference): Promise<PersistenceHydration> {
  return invoke<PersistenceHydration>("register_recent_project", { project }).catch((error) => { throw appError(error); });
}

export async function loadJobHistory(request: HistoryPageRequest): Promise<JobHistoryPage> {
  return invoke<JobHistoryPage>("load_job_history", { request }).catch((error) => { throw appError(error); });
}
