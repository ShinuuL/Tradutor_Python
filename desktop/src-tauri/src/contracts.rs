use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::fs;
use std::io::Read;
use std::path::{Component, Path, PathBuf};
use thiserror::Error;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub enum Operation {
    Scan,
    Translate,
    Retry,
    NoTokens,
    LowCost,
    Apply,
    Restore,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum JobOutcome {
    Succeeded,
    NeedsReview,
    Failed,
    Cancelled,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub enum TranslationModePreference {
    Translate,
    NoTokens,
    LowCost,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct SafePreferences {
    pub last_report_directory: Option<PathBuf>,
    pub engine_url: String,
    pub engine_model: String,
    pub scan_preset: String,
    pub max_file_mb: u32,
    pub scan_context: u32,
    pub scan_batch_size: u32,
    pub dedupe: bool,
    pub skip_plugin_js: bool,
    pub translation_mode: TranslationModePreference,
    pub chunk_size: u8,
    pub low_cost_threshold: f64,
}

impl Default for SafePreferences {
    fn default() -> Self {
        Self {
            last_report_directory: None,
            // Prefixo compativel com OpenAI incluido: o motor monta
            // "{base}/chat/completions" e a raiz nua devolveria 404 sempre.
            engine_url: "http://localhost:11434/v1".into(),
            engine_model: String::new(),
            scan_preset: "completo".into(),
            max_file_mb: 64,
            scan_context: 2,
            scan_batch_size: 16,
            dedupe: true,
            skip_plugin_js: true,
            translation_mode: TranslationModePreference::Translate,
            chunk_size: 16,
            low_cost_threshold: 0.8,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct RecentProjectReference {
    pub project_id: String,
    pub project_directory: PathBuf,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct ManagedJobStart {
    pub job_id: String,
    pub project_id: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct RegisteredArtifactReference {
    pub artifact_id: String,
    pub project_id: String,
    pub kind: String,
    pub path: PathBuf,
    pub sha256: String,
}

impl RegisteredArtifactReference {
    pub fn from_file(
        artifact_id: impl Into<String>,
        project_id: impl Into<String>,
        kind: impl Into<String>,
        path: &Path,
    ) -> std::io::Result<Self> {
        let path = path.canonicalize()?;
        let mut file = fs::File::open(&path)?;
        let mut digest = Sha256::new();
        let mut buffer = [0_u8; 16 * 1024];
        loop {
            let read = file.read(&mut buffer)?;
            if read == 0 {
                break;
            }
            digest.update(&buffer[..read]);
        }
        Ok(Self {
            artifact_id: artifact_id.into(),
            project_id: project_id.into(),
            kind: kind.into(),
            path,
            sha256: format!("{:x}", digest.finalize()),
        })
    }
}

pub(crate) fn derive_persisted_artifact_id(
    projects_dir: &Path,
    project_id: &str,
    kind: &str,
    path: &Path,
    sha256: &str,
) -> Option<String> {
    let managed_root = projects_dir.canonicalize().ok()?;
    let canonical_path = path.canonicalize().ok()?;
    if !matches_persisted_artifact_kind(kind, &canonical_path) {
        return None;
    }
    let relative = canonical_path.strip_prefix(&managed_root).ok()?;
    let project_component = relative
        .components()
        .next()
        .filter(|component| matches!(component, Component::Normal(_)))?;
    if project_component.as_os_str().to_string_lossy() != project_id {
        return None;
    }
    let mut digest = Sha256::new();
    digest.update(project_id.as_bytes());
    digest.update([0]);
    digest.update(kind.as_bytes());
    digest.update([0]);
    digest.update(relative.to_string_lossy().as_bytes());
    digest.update([0]);
    digest.update(sha256.as_bytes());
    Some(format!("artifact-{:x}", digest.finalize()))
}

pub(crate) fn matches_persisted_artifact_kind(kind: &str, path: &Path) -> bool {
    let Some(filename) = path.file_name().and_then(|value| value.to_str()) else {
        return false;
    };
    match kind {
        "scanJsonl" => path
            .extension()
            .and_then(|value| value.to_str())
            .is_some_and(|value| value.eq_ignore_ascii_case("jsonl")),
        "translationCsv" => filename.eq_ignore_ascii_case("translation_report.csv"),
        "translationReport" => filename.eq_ignore_ascii_case("translation_report.md"),
        "noTokensCsv" => filename.eq_ignore_ascii_case("no_tokens_report.csv"),
        "pendingReport" => filename.eq_ignore_ascii_case("pendencias.md"),
        "lowCostCsv" => filename.eq_ignore_ascii_case("low_cost_report.csv"),
        "lowCostReport" => filename.eq_ignore_ascii_case("low_cost_report.md"),
        "appliedManifest" | "restoreManifest" => {
            filename.eq_ignore_ascii_case("applied_manifest.json")
        }
        _ => false,
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct PersistedJob {
    pub job_id: String,
    pub operation: Operation,
    pub outcome: Option<JobOutcome>,
    pub exit_code: Option<i32>,
    #[serde(default)]
    pub interrupted: bool,
    pub recorded_at_unix_ms: u64,
    #[serde(default)]
    pub artifact_ids: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub(crate) struct PersistenceSnapshot {
    pub(crate) schema_version: u32,
    pub(crate) preferences: SafePreferences,
    pub(crate) recent_projects: Vec<RecentProjectReference>,
    pub(crate) registered_artifacts: Vec<RegisteredArtifactReference>,
    pub(crate) jobs: Vec<PersistedJob>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct PersistenceHydration {
    pub schema_version: u32,
    pub preferences: SafePreferences,
    pub recent_projects: Vec<RecentProjectReference>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct HistoryPageRequest {
    pub page: u32,
    pub page_size: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct JobHistoryPage {
    pub entries: Vec<PersistedJob>,
    pub total: u64,
    pub page: u32,
    pub page_size: u32,
    pub total_pages: u32,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum LogLevel {
    Info,
    Warning,
    Error,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct ScanRequest {
    pub roots: Vec<PathBuf>,
    pub output_base: PathBuf,
    pub max_file_mb: u32,
    #[serde(default)]
    pub scan_options: ScanOptions,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct ScanOptions {
    #[serde(default)]
    pub extensions: Vec<String>,
    #[serde(default = "default_scan_context")]
    pub context: u32,
    #[serde(default = "default_scan_batch_size")]
    pub batch_size: u32,
    #[serde(default)]
    pub dedupe: bool,
    #[serde(default)]
    pub skip_plugin_js: bool,
}

impl Default for ScanOptions {
    fn default() -> Self {
        Self {
            extensions: Vec::new(),
            context: default_scan_context(),
            batch_size: default_scan_batch_size(),
            dedupe: false,
            skip_plugin_js: false,
        }
    }
}

const fn default_scan_context() -> u32 {
    180
}

const fn default_scan_batch_size() -> u32 {
    500
}

/// Modelos anunciados por um servidor local compativel com OpenAI.
/// `reachable == false` com `error` preenchido e resultado valido, nao
/// falha: a interface precisa distinguir "servidor apagado" de "erro de
/// execucao" para orientar o usuario a ligar o Ollama.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct DiscoveredEngine {
    pub base_url: String,
    pub label: String,
    pub models: Vec<String>,
    pub reachable: bool,
    pub error: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct EngineDiscovery {
    pub servers: Vec<DiscoveredEngine>,
    pub default_base_url: String,
    pub default_model: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct AdapterDetection {
    pub engine: String,
    pub adapter: String,
    pub metadata: BTreeMap<String, serde_json::Value>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct TranslationRequest {
    pub scan_jsonl: PathBuf,
    pub output_dir: PathBuf,
    pub mode: Operation,
    pub chunk_size: u8,
    /// Optional so the full-translation path honours the model picked in the UI instead of
    /// silently falling back to the sidecar defaults. Absent means "sidecar default".
    #[serde(default)]
    pub engine_url: Option<String>,
    #[serde(default)]
    pub engine_model: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct RetrySelectionRequest {
    pub project_id: String,
    pub report_artifact_id: String,
    pub item_ids: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct ReapplyReportRequest {
    pub project_id: String,
    pub report_artifact_id: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct PrepareApplyRequest {
    pub report_artifact_id: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct ApplyConfirmationRequest {
    pub confirmation_token: String,
    pub summary_hash: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct RestoreConfirmationRequest {
    pub confirmation_token: String,
    pub summary_hash: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct PrepareRestoreRequest {
    pub manifest_artifact_id: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct SafeValidationIssue {
    pub file_identifier: Option<String>,
    pub rule: String,
    pub next_action: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, Error)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
#[error("{message}")]
pub struct SafeCommandError {
    pub message: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub validation_issue: Option<SafeValidationIssue>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct ImportTranslationMemoryRequest {
    pub source: PathBuf,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(
    tag = "event",
    rename_all = "camelCase",
    rename_all_fields = "camelCase"
)]
#[serde(deny_unknown_fields)]
pub enum JobEvent {
    Started {
        job_id: String,
        operation: Operation,
    },
    Progress {
        job_id: String,
        completed: u64,
        total: u64,
    },
    Artifact {
        job_id: String,
        kind: String,
        path: PathBuf,
    },
    Summary {
        job_id: String,
        outcome: JobOutcome,
        counts: BTreeMap<String, u64>,
    },
    Error {
        job_id: String,
        message: String,
        exit_code: i32,
    },
    Log {
        job_id: String,
        message: String,
        level: LogLevel,
    },
    Finished {
        job_id: String,
        outcome: JobOutcome,
        exit_code: i32,
    },
}

impl JobEvent {
    pub fn job_id(&self) -> &str {
        match self {
            Self::Started { job_id, .. }
            | Self::Progress { job_id, .. }
            | Self::Artifact { job_id, .. }
            | Self::Summary { job_id, .. }
            | Self::Error { job_id, .. }
            | Self::Log { job_id, .. }
            | Self::Finished { job_id, .. } => job_id,
        }
    }
}

#[derive(Debug, Error, PartialEq, Eq)]
pub enum ContractError {
    #[error("at least one scan root is required")]
    MissingRoots,
    #[error("maxFileMb must be between 1 and 4096")]
    InvalidMaxFileMb,
    #[error("scan context must be between 1 and 10000")]
    InvalidScanContext,
    #[error("scan batchSize must be between 1 and 10000")]
    InvalidScanBatchSize,
    #[error(
        "each scan extension must be a dotted suffix using only letters, digits, or underscores"
    )]
    InvalidScanExtension,
    #[error("chunkSize must be between 1 and 50")]
    InvalidChunkSize,
    #[error("translation mode is not supported by this request")]
    InvalidTranslationMode,
    #[error("a required path is empty")]
    EmptyPath,
    #[error("scan root does not exist or is not a directory")]
    InvalidScanRoot,
    #[error("adapter detection root does not exist or is not a directory")]
    InvalidAdapterRoot,
    #[error("scan JSONL does not exist or is not a file")]
    InvalidScanJsonl,
    #[error("path is outside the managed project directory")]
    OutsideProject,
    #[error("adapter detection returned an invalid response")]
    InvalidAdapterDetection,
    #[error("projectId is required")]
    EmptyProjectId,
    #[error("reportArtifactId is required")]
    EmptyReportArtifactId,
    #[error("at least one retry itemId is required")]
    EmptyRetryItemIds,
    #[error("retry itemId entries must not be empty")]
    InvalidRetryItemId,
}

impl ScanRequest {
    pub fn validate(&self) -> Result<(), ContractError> {
        if self.roots.is_empty() {
            return Err(ContractError::MissingRoots);
        }
        if self.output_base.as_os_str().is_empty() {
            return Err(ContractError::EmptyPath);
        }
        if self.roots.iter().any(|root| root.as_os_str().is_empty()) {
            return Err(ContractError::EmptyPath);
        }
        if !(1..=4096).contains(&self.max_file_mb) {
            return Err(ContractError::InvalidMaxFileMb);
        }
        self.scan_options.validate()?;
        if self.roots.iter().any(|root| {
            root.canonicalize()
                .map(|path| !path.is_dir())
                .unwrap_or(true)
        }) {
            return Err(ContractError::InvalidScanRoot);
        }
        Ok(())
    }

    pub fn validate_in_project(&self, project_dir: &Path) -> Result<(), ContractError> {
        self.validate()?;
        let project_dir = project_dir
            .canonicalize()
            .map_err(|_| ContractError::OutsideProject)?;
        let output_target =
            nearest_existing_ancestor(&self.output_base).ok_or(ContractError::OutsideProject)?;
        let output_target = output_target
            .canonicalize()
            .map_err(|_| ContractError::OutsideProject)?;
        if !output_target.is_dir() || !output_target.starts_with(&project_dir) {
            return Err(ContractError::OutsideProject);
        }
        Ok(())
    }
}

impl ScanOptions {
    pub fn validate(&self) -> Result<(), ContractError> {
        if !(1..=10_000).contains(&self.context) {
            return Err(ContractError::InvalidScanContext);
        }
        if !(1..=10_000).contains(&self.batch_size) {
            return Err(ContractError::InvalidScanBatchSize);
        }
        if self
            .extensions
            .iter()
            .any(|extension| !is_safe_extension(extension))
        {
            return Err(ContractError::InvalidScanExtension);
        }
        Ok(())
    }
}

impl AdapterDetection {
    pub fn validate(&self) -> Result<(), ContractError> {
        if self.engine.trim().is_empty() || self.adapter.trim().is_empty() {
            return Err(ContractError::InvalidAdapterDetection);
        }
        Ok(())
    }
}

pub fn validate_adapter_root(root: &Path) -> Result<(), ContractError> {
    if root.as_os_str().is_empty()
        || root
            .canonicalize()
            .map(|path| !path.is_dir())
            .unwrap_or(true)
    {
        return Err(ContractError::InvalidAdapterRoot);
    }
    Ok(())
}

fn is_safe_extension(extension: &str) -> bool {
    let suffix = extension.strip_prefix('.').unwrap_or_default();
    !suffix.is_empty()
        && suffix.len() <= 32
        && suffix
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || byte == b'_')
}

impl TranslationRequest {
    pub fn validate(&self) -> Result<(), ContractError> {
        if !(1..=50).contains(&self.chunk_size) {
            return Err(ContractError::InvalidChunkSize);
        }
        if self.scan_jsonl.as_os_str().is_empty() || self.output_dir.as_os_str().is_empty() {
            return Err(ContractError::EmptyPath);
        }
        if !self.scan_jsonl.is_file()
            || self
                .scan_jsonl
                .extension()
                .and_then(|value| value.to_str())
                .map(|value| value.eq_ignore_ascii_case("jsonl"))
                != Some(true)
        {
            return Err(ContractError::InvalidScanJsonl);
        }
        if matches!(
            self.mode,
            Operation::Scan | Operation::Retry | Operation::Apply | Operation::Restore
        ) {
            return Err(ContractError::InvalidTranslationMode);
        }
        Ok(())
    }

    pub fn validate_in_project(&self, project_dir: &Path) -> Result<(), ContractError> {
        self.validate()?;
        let project_dir = project_dir
            .canonicalize()
            .map_err(|_| ContractError::OutsideProject)?;
        let scan_jsonl = self
            .scan_jsonl
            .canonicalize()
            .map_err(|_| ContractError::InvalidScanJsonl)?;
        if !scan_jsonl.starts_with(&project_dir) {
            return Err(ContractError::OutsideProject);
        }
        let output_target =
            nearest_existing_ancestor(&self.output_dir).ok_or(ContractError::OutsideProject)?;
        let output_target = output_target
            .canonicalize()
            .map_err(|_| ContractError::OutsideProject)?;
        if !output_target.is_dir() || !output_target.starts_with(&project_dir) {
            return Err(ContractError::OutsideProject);
        }
        Ok(())
    }
}

impl RetrySelectionRequest {
    pub fn validate(&self) -> Result<(), ContractError> {
        if self.project_id.trim().is_empty() {
            return Err(ContractError::EmptyProjectId);
        }
        if self.report_artifact_id.trim().is_empty() {
            return Err(ContractError::EmptyReportArtifactId);
        }
        if self.item_ids.is_empty() {
            return Err(ContractError::EmptyRetryItemIds);
        }
        if self
            .item_ids
            .iter()
            .any(|item_id| item_id.trim().is_empty())
        {
            return Err(ContractError::InvalidRetryItemId);
        }
        Ok(())
    }
}

impl ReapplyReportRequest {
    pub fn validate(&self) -> Result<(), ContractError> {
        if self.project_id.trim().is_empty() {
            return Err(ContractError::EmptyProjectId);
        }
        if self.report_artifact_id.trim().is_empty() {
            return Err(ContractError::EmptyReportArtifactId);
        }
        Ok(())
    }
}

fn nearest_existing_ancestor(path: &Path) -> Option<&Path> {
    std::iter::successors(Some(path), |candidate| candidate.parent())
        .find(|candidate| candidate.exists())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn serializes_requests_in_camel_case_without_free_arguments() {
        let request = ScanRequest {
            roots: vec![std::env::current_dir().expect("current directory")],
            output_base: PathBuf::from("C:/Reports/scan"),
            max_file_mb: 32,
            scan_options: ScanOptions::default(),
        };
        let value = serde_json::to_value(request).expect("serialize request");
        assert_eq!(value["outputBase"], "C:/Reports/scan");
        assert_eq!(value["maxFileMb"], 32);
        assert!(value.get("args").is_none());
    }

    #[test]
    fn serializes_validated_scan_options_without_free_arguments() {
        let request: ScanRequest = serde_json::from_str(
            r#"{
                "roots": ["C:/Games/example"],
                "outputBase": "C:/Reports/example",
                "maxFileMb": 64,
                "scanOptions": {
                    "extensions": [".dat", ".bin"],
                    "context": 240,
                    "batchSize": 200,
                    "dedupe": true,
                    "skipPluginJs": true
                }
            }"#,
        )
        .expect("deserialize typed scan request");

        let value = serde_json::to_value(request).expect("serialize scan request");
        assert_eq!(
            value["scanOptions"]["extensions"],
            serde_json::json!([".dat", ".bin"])
        );
        assert_eq!(value["scanOptions"]["context"], 240);
        assert!(value.get("args").is_none());
    }

    #[test]
    fn rejects_scan_options_with_an_unsafe_extension_or_out_of_range_limits() {
        let request: ScanRequest = serde_json::from_str(
            r#"{
                "roots": ["C:/Games/example"],
                "outputBase": "C:/Reports/example",
                "maxFileMb": 64,
                "scanOptions": {
                    "extensions": ["--events-jsonl"],
                    "context": 240,
                    "batchSize": 200,
                    "dedupe": false,
                    "skipPluginJs": false
                }
            }"#,
        )
        .expect("deserialize typed scan request");

        assert_eq!(request.validate(), Err(ContractError::InvalidScanExtension));
    }

    #[test]
    fn serializes_typed_adapter_detection_with_metadata() {
        let detection: AdapterDetection = serde_json::from_str(
            r#"{"engine":"renpy","adapter":"renpy","metadata":{"rpy_count":1}}"#,
        )
        .expect("deserialize sidecar detection");

        let value = serde_json::to_value(detection).expect("serialize detection");
        assert_eq!(value["engine"], "renpy");
        assert_eq!(value["metadata"]["rpy_count"], 1);
    }

    #[test]
    fn rejects_out_of_range_request_values() {
        let request = TranslationRequest {
            scan_jsonl: std::env::current_dir()
                .expect("current directory")
                .join("missing.jsonl"),
            output_dir: PathBuf::from("output"),
            mode: Operation::Translate,
            chunk_size: 51,
            engine_url: None,
            engine_model: None,
        };
        assert_eq!(request.validate(), Err(ContractError::InvalidChunkSize));
    }

    #[test]
    fn serializes_retry_selection_requests_without_paths() {
        let request: RetrySelectionRequest = serde_json::from_str(
            r#"{"projectId":"game-1","reportArtifactId":"artifact-7","itemIds":["T0002","T0001"]}"#,
        )
        .expect("deserialize retry selection");
        let value = serde_json::to_value(&request).expect("serialize retry selection");

        assert_eq!(value["projectId"], "game-1");
        assert_eq!(value["reportArtifactId"], "artifact-7");
        assert_eq!(value["itemIds"], serde_json::json!(["T0002", "T0001"]));
        assert!(value.get("scanJsonl").is_none());
        assert!(value.get("outputDir").is_none());
        assert!(request.validate().is_ok());
    }

    #[test]
    fn prepare_apply_accepts_only_a_registered_report_identifier() {
        let request: PrepareApplyRequest =
            serde_json::from_str(r#"{"reportArtifactId":"artifact-7"}"#)
                .expect("deserialize registered report request");
        let value = serde_json::to_value(&request).expect("serialize request");

        assert_eq!(
            value,
            serde_json::json!({ "reportArtifactId": "artifact-7" })
        );
        assert!(serde_json::from_str::<PrepareApplyRequest>(
            r#"{"reportArtifactId":"artifact-7","gameRoot":"C:/Games/game"}"#,
        )
        .is_err());
    }

    #[test]
    fn managed_job_start_serializes_only_managed_ids() {
        let started = ManagedJobStart {
            job_id: "job-11".into(),
            project_id: "game-1".into(),
        };

        assert_eq!(
            serde_json::to_value(started).expect("serialize managed job start"),
            serde_json::json!({
                "jobId": "job-11",
                "projectId": "game-1"
            })
        );
    }

    #[test]
    fn rejects_retry_selection_requests_with_missing_ids() {
        let empty_ids = RetrySelectionRequest {
            project_id: "game-1".into(),
            report_artifact_id: "artifact-7".into(),
            item_ids: Vec::new(),
        };
        assert_eq!(empty_ids.validate(), Err(ContractError::EmptyRetryItemIds));

        let blank_id = RetrySelectionRequest {
            project_id: "game-1".into(),
            report_artifact_id: "artifact-7".into(),
            item_ids: vec![" ".into()],
        };
        assert_eq!(blank_id.validate(), Err(ContractError::InvalidRetryItemId));
    }

    #[test]
    fn rejects_unknown_request_fields_and_paths_outside_project() {
        let unknown = serde_json::from_str::<ScanRequest>(
            r#"{"roots":[],"outputBase":"x","maxFileMb":1,"args":["bad"]}"#,
        );
        assert!(unknown.is_err());
        let root = std::env::temp_dir().join(format!("tdg-contracts-{}", std::process::id()));
        let project = root.join("project");
        std::fs::create_dir_all(&project).expect("create project");
        let scan = project.join("scan.jsonl");
        std::fs::write(&scan, "{}").expect("write scan");
        let request = TranslationRequest {
            scan_jsonl: scan,
            output_dir: root.join("outside/output"),
            mode: Operation::Translate,
            chunk_size: 1,
            engine_url: None,
            engine_model: None,
        };
        assert!(request.validate_in_project(&project).is_err());
        std::fs::remove_dir_all(root).expect("cleanup");
    }

    #[test]
    fn serializes_finished_events_with_counts_level_and_exit_code() {
        let event = JobEvent::Finished {
            job_id: "job-12".into(),
            outcome: JobOutcome::Succeeded,
            exit_code: 0,
        };
        let value = serde_json::to_value(event).expect("serialize event");
        assert_eq!(value["event"], "finished");
        assert_eq!(value["jobId"], "job-12");
        assert_eq!(value["exitCode"], 0);
        let log = JobEvent::Log {
            job_id: "job-12".into(),
            message: "warn".into(),
            level: LogLevel::Warning,
        };
        assert_eq!(
            serde_json::to_value(log).expect("serialize log")["level"],
            "warning"
        );
        let summary = JobEvent::Summary {
            job_id: "job-12".into(),
            outcome: JobOutcome::Succeeded,
            counts: BTreeMap::from([("tm_hit".into(), 2)]),
        };
        assert_eq!(
            serde_json::to_value(summary).expect("serialize summary")["counts"]["tm_hit"],
            2
        );
    }
}
