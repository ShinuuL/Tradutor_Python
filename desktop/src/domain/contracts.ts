export type Operation = "scan" | "translate" | "retry" | "noTokens" | "lowCost" | "apply" | "restore";
export type JobOutcome = "succeeded" | "needs_review" | "failed" | "cancelled";
export type LogLevel = "info" | "warning" | "error";
export type TranslationModePreference = "translate" | "noTokens" | "lowCost";

export interface SafePreferences {
  lastReportDirectory: string | null;
  engineUrl: string;
  engineModel: string;
  scanPreset: string;
  maxFileMb: number;
  scanContext: number;
  scanBatchSize: number;
  dedupe: boolean;
  skipPluginJs: boolean;
  translationMode: TranslationModePreference;
  chunkSize: number;
  lowCostThreshold: number;
}

export interface RecentProjectReference {
  projectId: string;
  projectDirectory: string;
}

export interface PersistenceHydration {
  schemaVersion: number;
  preferences: SafePreferences;
  recentProjects: RecentProjectReference[];
}

export interface PersistedJob {
  jobId: string;
  operation: Operation;
  outcome: JobOutcome;
  exitCode: number | null;
  interrupted: boolean;
  recordedAtUnixMs: number;
  artifactIds: string[];
}

export interface HistoryPageRequest {
  page: number;
  pageSize: number;
}

export interface JobHistoryPage extends HistoryPageRequest {
  entries: PersistedJob[];
  total: number;
  totalPages: number;
}

export interface DiscoveredEngine {
  baseUrl: string;
  label: string;
  models: string[];
  reachable: boolean;
  error: string | null;
}

export interface EngineDiscovery {
  servers: DiscoveredEngine[];
  defaultBaseUrl: string;
  defaultModel: string | null;
}

export interface AdapterDetection {
  engine: string;
  adapter: string;
  metadata: Record<string, unknown>;
}

export interface ScanRequest {
  roots: string[];
  outputBase: string;
  maxFileMb: number;
  scanOptions?: ScanOptions;
}

export interface ScanOptions {
  extensions: string[];
  context: number;
  batchSize: number;
  dedupe: boolean;
  skipPluginJs: boolean;
}

export interface TranslationRequest {
  scanJsonl: string;
  outputDir: string;
  mode: "translate";
  chunkSize: number;
  engineUrl?: string;
  engineModel?: string;
}

export interface ManagedJobStart {
  jobId: string;
  projectId: string;
}

export interface RetrySelectionRequest {
  projectId: string;
  reportArtifactId: string;
  itemIds: string[];
}

export interface ReapplyReportRequest {
  projectId: string;
  reportArtifactId: string;
}

export interface NoTokensRequest {
  scanJsonl: string;
  outputDir: string;
  engineName: string;
}

export interface LowCostRequest {
  scanJsonl: string;
  outputDir: string;
  chunkSize: number;
  threshold: number;
  engineUrl?: string;
  engineModel?: string;
}

export interface PrepareApplyRequest {
  reportArtifactId: string;
}

export interface ConfirmationRequest {
  confirmationToken: string;
  summaryHash: string;
}

export interface PrepareRestoreRequest {
  manifestArtifactId: string;
}

export interface SafeValidationIssue {
  fileIdentifier?: string;
  rule: string;
  nextAction: string;
}

export interface SafeCommandError {
  message: string;
  validationIssue?: SafeValidationIssue;
}

export interface ImportTranslationMemoryRequest {
  source: string;
}

export type JobEvent =
  | { event: "started"; jobId: string; operation: Operation }
  | { event: "progress"; jobId: string; completed: number; total: number }
  | { event: "artifact"; jobId: string; kind: string; path: string }
  | { event: "summary"; jobId: string; outcome: JobOutcome; counts: Record<string, number> }
  | { event: "error"; jobId: string; message: string; exitCode: number }
  | { event: "log"; jobId: string; message: string; level: LogLevel }
  | { event: "finished"; jobId: string; outcome: JobOutcome; exitCode: number };

export type CancelResult = "cancelled" | "alreadyCancelled" | "unknownJob" | { failed: string };

export type ReviewSort = "itemId" | "status" | "file" | "line";
export type SortDirection = "ascending" | "descending";

export interface ReviewRequest {
  projectId: string;
  status?: string;
  sortBy: ReviewSort;
  sortDirection: SortDirection;
  page: number;
  pageSize: number;
}

export interface ExistingTranslationLinkRequest {
  translatedDir: string;
  scanJsonl?: string;
}

export interface ExistingTranslationLink {
  projectId: string;
  reportArtifactId: string;
}

export interface ReviewRow {
  itemId: string;
  status: string;
  file: string;
  line: string;
  source: string;
  translated: string;
  notes: string;
}

export interface ReviewCounts {
  tmHit: number;
  llm: number;
  pending: number;
  needsReview: number;
  failed: number;
  skip: number;
}

export interface ReviewPage {
  rows: ReviewRow[];
  counts: ReviewCounts;
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
  reportArtifactId?: string;
}

export interface ArtifactPreview {
  artifactId: string;
  content: string;
  truncated: boolean;
}

export interface AffectedArtifact {
  artifactId: string;
  relativePath: string;
  sha256: string;
}

export interface ApplySummary {
  translatedDir: string;
  gameRoot: string;
  manifestPath: string;
  affectedFiles: AffectedArtifact[];
  summaryHash: string;
  confirmationToken?: string;
}

export interface RestoreSummary {
  manifestArtifactId: string;
  manifestPath: string;
  gameRoot: string;
  entryCount: number;
  summaryHash: string;
  confirmationToken?: string;
}

export interface ApplyAuthorization {
  authorizationToken: string;
}

export interface ImportTranslationMemoryResult {
  imported: number;
  duplicates: number;
  invalid: number;
  destination: string;
  provenancePath: string;
}
