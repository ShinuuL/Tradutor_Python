use crate::commands::args::{ApplyRequest, ConfirmedApply, RestoreRequest};
use crate::confirmation::{
    secure_id, AffectedArtifact, ApplySummary, ConfirmationError, ConfirmationStore,
};
use crate::contracts::{
    derive_persisted_artifact_id, matches_persisted_artifact_kind, PrepareApplyRequest,
    PrepareRestoreRequest, ReapplyReportRequest, RegisteredArtifactReference, RetrySelectionRequest,
    SafeValidationIssue,
};
use csv::ReaderBuilder;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use sha2::Digest;
use std::cmp::Ordering;
use std::collections::{BTreeMap, BTreeSet, HashSet};
use std::fs;
use std::io::{BufRead, BufReader, Read};
use std::path::{Component, Path, PathBuf};
use std::sync::{Arc, Mutex, OnceLock};
use thiserror::Error;

pub const MAX_REVIEW_PAGE_SIZE: u16 = 100;
pub(crate) const REVIEW_REPORT_NAME: &str = "translation_report.csv";
const MAX_ARTIFACT_PREVIEW_BYTES: usize = 8 * 1024;
const ALLOWED_STATUSES: &[&str] = &["tm_hit", "llm", "needs_review", "failed", "pending", "skip"];
static TM_IMPORT_LOCKS: OnceLock<Mutex<BTreeMap<PathBuf, Arc<Mutex<()>>>>> = OnceLock::new();
const APPLY_REAUTHORIZE_ACTION: &str = "Feche este diálogo e gere um novo resumo de aplicação.";
const RESTORE_REAUTHORIZE_ACTION: &str = "Feche este diálogo e gere um novo resumo de restauração.";

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct ReviewRequest {
    pub project_id: String,
    pub status: Option<String>,
    pub sort_by: ReviewSort,
    pub sort_direction: SortDirection,
    pub page: u32,
    pub page_size: u16,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub enum ReviewSort {
    ItemId,
    Status,
    File,
    Line,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub enum SortDirection {
    Ascending,
    Descending,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ReviewRow {
    pub item_id: String,
    pub status: String,
    pub file: String,
    pub line: String,
    pub source: String,
    pub translated: String,
    pub notes: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ReviewPage {
    pub rows: Vec<ReviewRow>,
    pub counts: ReviewCounts,
    pub total: usize,
    pub page: u32,
    pub page_size: u16,
    pub total_pages: u32,
    pub report_artifact_id: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ExistingTranslationLink {
    pub project_id: String,
    pub report_artifact_id: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct ExistingTranslationLinkRequest {
    pub translated_dir: PathBuf,
    #[serde(default)]
    pub scan_jsonl: Option<PathBuf>,
}

#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ReviewCounts {
    pub tm_hit: usize,
    pub llm: usize,
    pub pending: usize,
    pub needs_review: usize,
    pub failed: usize,
    pub skip: usize,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ArtifactPreview {
    pub artifact_id: String,
    pub content: String,
    pub truncated: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct RestoreSummary {
    pub manifest_artifact_id: String,
    pub manifest_path: PathBuf,
    pub game_root: PathBuf,
    pub entry_count: usize,
    pub summary_hash: String,
    pub confirmation_token: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ApplyAuthorization {
    pub authorization_token: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ArtifactKind {
    ScanJsonl,
    ReviewCsv,
    Manifest,
    Report,
}

#[derive(Debug, Clone)]
struct RegisteredArtifact {
    canonical_path: PathBuf,
    canonical_project: PathBuf,
    sha256: String,
    kind: ArtifactKind,
}

#[derive(Debug, Default)]
pub struct ArtifactRegistry {
    entries: BTreeMap<String, RegisteredArtifact>,
}

#[derive(Debug, Error, PartialEq, Eq)]
pub enum ReportError {
    #[error("project identifier is invalid")]
    InvalidProjectId,
    #[error("project is not a known managed directory")]
    UnknownProject,
    #[error("translation review CSV is missing")]
    MissingReviewReport,
    #[error("review status is not supported")]
    InvalidStatus,
    #[error("review CSV could not be read: {0}")]
    Csv(String),
    #[error("artifact was not registered")]
    UnknownArtifact,
    #[error("artifact is outside the managed project")]
    ArtifactOutsideProject,
    #[error("artifact no longer matches its registered canonical path")]
    ArtifactChanged,
    #[error("translation memory source is not a file")]
    InvalidTranslationMemorySource,
    #[error("translation memory could not be read or written: {0}")]
    TranslationMemoryIo(String),
    #[error("translated directory is not inside managed projects")]
    UnmanagedTranslatedDirectory,
    #[error("game root is not an existing directory")]
    InvalidGameRoot,
    #[error("apply report has no registered translation association")]
    MissingApplyAssociation,
    #[error("registered scan does not identify one existing game root")]
    InvalidRegisteredGameRoot,
    #[error("registered scan has more than one game root; scan one game before applying")]
    AmbiguousApplyGameRoots,
    #[error("manifest is not a valid JSON object")]
    InvalidManifest,
    #[error("secure confirmation could not be created: {0}")]
    Confirmation(String),
    #[error("retry selection must contain at least one item id")]
    EmptyRetrySelection,
    #[error("retry item ids are not present in the registered report: {0}")]
    UnknownRetryItemIds(String),
    #[error("retry is allowed only for failed or needs_review items: {0}")]
    RetrySelectionNotAllowed(String),
    #[error("retry report does not match the selected project")]
    RetryReportProjectMismatch,
    #[error("project scan JSONL is missing")]
    MissingProjectScan,
    #[error("more than one project scan JSONL was found; select the scan report to use")]
    AmbiguousProjectScan,
    #[error("retry report has no registered scan/output association")]
    MissingRetryAssociation,
}

#[derive(Debug, PartialEq, Eq)]
pub enum ApprovedActionError {
    Confirmation(ConfirmationError),
    Validation(SafeValidationIssue),
}

impl std::fmt::Display for ApprovedActionError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Confirmation(error) => error.fmt(f),
            Self::Validation(issue) => write!(f, "{}", issue.rule),
        }
    }
}

impl std::error::Error for ApprovedActionError {}

impl From<ConfirmationError> for ApprovedActionError {
    fn from(value: ConfirmationError) -> Self {
        Self::Confirmation(value)
    }
}

impl From<SafeValidationIssue> for ApprovedActionError {
    fn from(value: SafeValidationIssue) -> Self {
        Self::Validation(value)
    }
}

#[derive(Debug, Default)]
pub struct ReportState {
    artifacts: ArtifactRegistry,
    retry_associations: BTreeMap<String, RetryAssociation>,
    current_review_artifact_ids: BTreeMap<PathBuf, String>,
    confirmations: ConfirmationStore,
    pending_apply: BTreeMap<String, PendingApply>,
    approved_apply: BTreeMap<String, ApprovedApply>,
    pending_restore: BTreeMap<String, PendingRestore>,
    approved_restore: BTreeMap<String, ApprovedRestore>,
    latest_manifest_artifact_id: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ResolvedRetrySelection {
    pub project_dir: PathBuf,
    pub scan_jsonl: PathBuf,
    pub output_dir: PathBuf,
    pub item_ids: Vec<String>,
}

#[derive(Debug, Clone)]
struct RetryAssociation {
    canonical_project: PathBuf,
    scan_artifact_id: String,
    canonical_output_dir: PathBuf,
}

#[derive(Debug)]
struct PendingApply {
    summary: ApplySummary,
    projects_dir: PathBuf,
    snapshot_id: String,
}

#[derive(Debug)]
struct ApprovedApply {
    confirmed: ConfirmedApply,
    snapshot_dir: PathBuf,
    manifest_path: PathBuf,
    manifest_sha256: String,
    expected_files: BTreeMap<PathBuf, String>,
}

#[derive(Debug)]
struct FrozenApplySnapshot {
    snapshot_dir: PathBuf,
    manifest_path: PathBuf,
    manifest_sha256: String,
    expected_files: BTreeMap<PathBuf, String>,
}

#[derive(Debug)]
struct PendingRestore {
    summary: RestoreSummary,
    projects_dir: PathBuf,
    source_manifest_sha256: String,
    inputs: ValidatedRestoreInputs,
}

#[derive(Debug)]
struct ApprovedRestore {
    request: RestoreRequest,
    snapshot_dir: PathBuf,
    manifest_path: PathBuf,
    manifest_sha256: String,
    expected_files: BTreeMap<PathBuf, String>,
    source_manifest_path: PathBuf,
    source_manifest_sha256: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct ValidatedRestoreInputs {
    game_root: PathBuf,
    backups: BTreeMap<PathBuf, ValidatedRestoreBackup>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct ValidatedRestoreBackup {
    path: PathBuf,
    sha256: String,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
struct SnapshotManifest {
    schema_version: u8,
    files: Vec<SnapshotManifestFile>,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
struct SnapshotManifestFile {
    relative_path: String,
    sha256: String,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
struct RestoreSnapshotManifest {
    schema_version: u8,
    source_manifest_sha256: String,
    game_root: PathBuf,
    files: Vec<RestoreSnapshotManifestFile>,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
struct RestoreSnapshotManifestFile {
    relative_path: String,
    backup_relative_path: String,
    sha256: String,
}

impl ReportState {
    pub fn from_persisted_artifacts(
        projects_dir: &Path,
        artifacts: &[RegisteredArtifactReference],
    ) -> Result<Self, ReportError> {
        let canonical_projects = projects_dir
            .canonicalize()
            .map_err(|_| ReportError::UnknownProject)?;
        let mut state = Self::default();

        for artifact in artifacts {
            state
                .artifacts
                .insert_persisted(&canonical_projects, artifact)?;
            if matches!(
                persisted_artifact_kind(&artifact.kind, &artifact.path),
                Some(ArtifactKind::Manifest)
            ) {
                state.latest_manifest_artifact_id = Some(artifact.artifact_id.clone());
            }
        }

        Ok(state)
    }

    pub fn load_review(
        &mut self,
        projects_dir: &Path,
        request: ReviewRequest,
    ) -> Result<ReviewPage, ReportError> {

        let (project_dir, report) = self.current_review_report_path(projects_dir, &request.project_id)?;
        let mut page = load_review_from_path(&report, request.clone())?;
        page.report_artifact_id = Some(self.current_review_artifact_id(&project_dir, &report)?);
        Ok(page)
    }

    pub fn link_existing_translated_directory(
        &mut self,
        projects_dir: &Path,
        translated_dir: &Path,
        selected_scan: Option<&Path>,
    ) -> Result<ExistingTranslationLink, ReportError> {
        let translated_dir = translated_dir
            .canonicalize()
            .map_err(|_| ReportError::UnmanagedTranslatedDirectory)?;
        if translated_dir.file_name().and_then(|value| value.to_str()) != Some("traduzido") {
            return Err(ReportError::UnmanagedTranslatedDirectory);
        }
        let report = translated_dir.join(REVIEW_REPORT_NAME);
        let project = translated_dir.parent().ok_or(ReportError::UnmanagedTranslatedDirectory)?;
        let scan = resolve_project_scan(project, selected_scan, &report)?;
        let report_artifact_id = self.register_retry_association(projects_dir, &scan, &translated_dir, &report)?;
        let project_id = project.file_name().ok_or(ReportError::UnknownProject)?
            .to_string_lossy().into_owned();
        Ok(ExistingTranslationLink { project_id, report_artifact_id })
    }
}

fn resolve_project_scan(
    project: &Path,
    selected_scan: Option<&Path>,
    report: &Path,
) -> Result<PathBuf, ReportError> {
    if let Some(scan) = selected_scan {
        let scan = scan.canonicalize().map_err(|_| ReportError::MissingProjectScan)?;
        if !scan.is_file()
            || !scan.starts_with(project)
            || !scan.extension().and_then(|value| value.to_str()).is_some_and(|value| value.eq_ignore_ascii_case("jsonl"))
        {
            return Err(ReportError::MissingProjectScan);
        }
        return Ok(scan);
    }

    let candidates = project_scan_candidates(project)?;
    if candidates.is_empty() {
        return Err(ReportError::MissingProjectScan);
    }

    // Um projeto pode guardar varias varreduras — uma parcial da primeira
    // tentativa e outra completa feita depois. `reapply` e `retry` exigem
    // metadados de TODO arquivo citado no relatorio e abortam nomeando os
    // que faltam; escolher pelo nome sorteava qual das duas ia falhar. A
    // cobertura do relatorio e o criterio que decide, entao a associacao ja
    // nasce utilizavel.
    let required = report_files(report)?;
    for candidate in &candidates {
        if scan_covers(candidate, &required)? {
            return Ok(candidate.clone());
        }
    }

    // Nenhuma cobre: uma varredura sozinha e melhor que recusar, porque o
    // erro do worker nomeia os arquivos ausentes e orienta a correcao.
    match candidates.len() {
        1 => Ok(candidates.into_iter().next().expect("one candidate")),
        _ => Err(ReportError::AmbiguousProjectScan),
    }
}

/// `start_scan_job` passa `--out <projeto>/scan` e o extrator anexa as
/// extensoes, produzindo o ARQUIVO `<projeto>/scan.jsonl` ao lado de
/// `scan.csv` e `scan.summary.md`. Procurar so por uma PASTA `scan/` fazia a
/// deteccao falhar em todo projeto gerado pelo aplicativo. O nome canonico
/// vem primeiro; os demais mantem ordem estavel entre execucoes.
fn project_scan_candidates(project: &Path) -> Result<Vec<PathBuf>, ReportError> {
    let mut candidates = Vec::new();
    let canonical = project.join("scan.jsonl");
    if canonical.is_file() {
        candidates.push(canonical.canonicalize().map_err(|_| ReportError::MissingProjectScan)?);
    }

    let mut others = Vec::new();
    let entries = fs::read_dir(project).map_err(|_| ReportError::MissingProjectScan)?;
    for entry in entries {
        let path = entry.map_err(|_| ReportError::MissingProjectScan)?.path();
        if path.is_file()
            && path.extension().and_then(|value| value.to_str()).is_some_and(|value| value.eq_ignore_ascii_case("jsonl"))
        {
            others.push(path.canonicalize().map_err(|_| ReportError::MissingProjectScan)?);
        }
    }
    let scan_dir = project.join("scan");
    if scan_dir.is_dir() {
        collect_jsonl_files(&scan_dir, &mut others)?;
    }
    others.sort();
    for path in others {
        if !candidates.contains(&path) {
            candidates.push(path);
        }
    }
    Ok(candidates)
}

/// Caminhos chegam com separador do Windows e caixa variavel entre o CSV e o
/// JSONL; a comparacao normaliza os dois para nao errar por formatacao.
fn normalized_relative_file(value: &str) -> String {
    value.replace('\\', "/").to_ascii_lowercase()
}

fn report_files(report: &Path) -> Result<HashSet<String>, ReportError> {
    let mut reader = ReaderBuilder::new()
        .flexible(true)
        .from_path(report)
        .map_err(|error| ReportError::Csv(error.to_string()))?;
    let headers = reader
        .headers()
        .map_err(|error| ReportError::Csv(error.to_string()))?
        .clone();
    let Some(file_column) = headers.iter().position(|name| name.trim() == "file") else {
        return Ok(HashSet::new());
    };
    let mut files = HashSet::new();
    for record in reader.records() {
        let record = record.map_err(|error| ReportError::Csv(error.to_string()))?;
        if let Some(value) = record.get(file_column) {
            if !value.trim().is_empty() {
                files.insert(normalized_relative_file(value));
            }
        }
    }
    Ok(files)
}

fn scan_covers(scan: &Path, required: &HashSet<String>) -> Result<bool, ReportError> {
    if required.is_empty() {
        return Ok(true);
    }
    let file = fs::File::open(scan).map_err(|_| ReportError::MissingProjectScan)?;
    let mut missing = required.clone();
    for line in BufReader::new(file).lines() {
        let line = line.map_err(|_| ReportError::MissingProjectScan)?;
        if line.trim().is_empty() {
            continue;
        }
        let Ok(value) = serde_json::from_str::<Value>(&line) else {
            continue;
        };
        if let Some(entry) = value.get("file").and_then(Value::as_str) {
            missing.remove(&normalized_relative_file(entry));
            if missing.is_empty() {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

fn collect_jsonl_files(directory: &Path, scans: &mut Vec<PathBuf>) -> Result<(), ReportError> {
    let entries = fs::read_dir(directory).map_err(|_| ReportError::MissingProjectScan)?;
    for entry in entries {
        let path = entry.map_err(|_| ReportError::MissingProjectScan)?.path();
        if path.is_dir() {
            collect_jsonl_files(&path, scans)?;
        } else if path.is_file()
            && path.extension().and_then(|value| value.to_str()).is_some_and(|value| value.eq_ignore_ascii_case("jsonl"))
        {
            scans.push(path.canonicalize().map_err(|_| ReportError::MissingProjectScan)?);
        }
    }
    Ok(())
}

impl ReportState {
    fn current_review_report_path(
        &self,
        projects_dir: &Path,
        project_id: &str,
    ) -> Result<(PathBuf, PathBuf), ReportError> {
        let project_dir = resolve_project(projects_dir, project_id)?;
        if let Some((_report_artifact_id, association)) = self
            .retry_associations
            .iter()
            .find(|(_, association)| association.canonical_project == project_dir)
        {
            let report = association.canonical_output_dir.join(REVIEW_REPORT_NAME);
            if report.is_file() {
                return Ok((project_dir, report));
            }
        }
        review_report_path(projects_dir, project_id)
    }

    pub fn preview_artifact(&self, artifact_id: &str) -> Result<ArtifactPreview, ReportError> {
        let path = self.artifacts.resolve(artifact_id)?;
        let mut bytes = Vec::with_capacity(MAX_ARTIFACT_PREVIEW_BYTES + 1);
        fs::File::open(path)
            .map_err(|error| ReportError::Csv(error.to_string()))?
            .take((MAX_ARTIFACT_PREVIEW_BYTES + 1) as u64)
            .read_to_end(&mut bytes)
            .map_err(|error| ReportError::Csv(error.to_string()))?;
        let truncated = bytes.len() > MAX_ARTIFACT_PREVIEW_BYTES;
        bytes.truncate(MAX_ARTIFACT_PREVIEW_BYTES);
        let mut content = String::from_utf8_lossy(&bytes).into_owned();
        while content.len() > MAX_ARTIFACT_PREVIEW_BYTES {
            content.pop();
        }
        Ok(ArtifactPreview {
            artifact_id: artifact_id.to_owned(),
            content,
            truncated,
        })
    }

    pub fn register_retry_association(
        &mut self,
        projects_dir: &Path,
        scan_jsonl: &Path,
        output_dir: &Path,
        report: &Path,
    ) -> Result<String, ReportError> {
        let canonical_projects = projects_dir
            .canonicalize()
            .map_err(|_| ReportError::UnknownProject)?;
        let canonical_scan = scan_jsonl
            .canonicalize()
            .map_err(|_| ReportError::MissingProjectScan)?;
        let canonical_output = output_dir
            .canonicalize()
            .map_err(|_| ReportError::RetryReportProjectMismatch)?;
        let canonical_report = report
            .canonicalize()
            .map_err(|_| ReportError::MissingReviewReport)?;
        if !canonical_scan.is_file()
            || canonical_scan
                .extension()
                .and_then(|extension| extension.to_str())
                .map(|extension| extension.eq_ignore_ascii_case("jsonl"))
                != Some(true)
            || !canonical_output.is_dir()
            || !canonical_report.is_file()
            || canonical_report != canonical_output.join(REVIEW_REPORT_NAME)
        {
            return Err(ReportError::RetryReportProjectMismatch);
        }
        let project_component = canonical_report
            .strip_prefix(&canonical_projects)
            .ok()
            .and_then(|relative| relative.components().next())
            .filter(|component| matches!(component, Component::Normal(_)))
            .ok_or(ReportError::RetryReportProjectMismatch)?;
        let canonical_project = canonical_projects
            .join(project_component.as_os_str())
            .canonicalize()
            .map_err(|_| ReportError::UnknownProject)?;
        if !canonical_project.is_dir()
            || !canonical_project.starts_with(&canonical_projects)
            || !canonical_scan.starts_with(&canonical_project)
            || !canonical_output.starts_with(&canonical_project)
            || !canonical_report.starts_with(&canonical_project)
        {
            return Err(ReportError::RetryReportProjectMismatch);
        }
        let scan_artifact_id = self.artifacts.register_or_reuse(
            &canonical_project,
            &canonical_scan,
            ArtifactKind::ScanJsonl,
        )?;
        let report_artifact_id = self.artifacts.register(
            &canonical_project,
            &canonical_report,
            ArtifactKind::ReviewCsv,
        )?;
        self.current_review_artifact_ids
            .insert(canonical_report, report_artifact_id.clone());
        self.retry_associations.insert(
            report_artifact_id.clone(),
            RetryAssociation {
                canonical_project,
                scan_artifact_id,
                canonical_output_dir: canonical_output,
            },
        );
        Ok(report_artifact_id)
    }

    pub fn register_retry_report_from_source(
        &mut self,
        source_report_artifact_id: &str,
        report: &Path,
    ) -> Result<String, ReportError> {
        let source_report = self
            .artifacts
            .entries
            .get(source_report_artifact_id)
            .ok_or(ReportError::UnknownArtifact)?;
        let association = self
            .retry_associations
            .get(source_report_artifact_id)
            .cloned()
            .ok_or(ReportError::MissingRetryAssociation)?;
        let canonical_report = report
            .canonicalize()
            .map_err(|_| ReportError::MissingReviewReport)?;
        if source_report.kind != ArtifactKind::ReviewCsv
            || source_report.canonical_project != association.canonical_project
            || source_report.canonical_path != canonical_report
            || canonical_report != association.canonical_output_dir.join(REVIEW_REPORT_NAME)
        {
            return Err(ReportError::RetryReportProjectMismatch);
        }
        self.artifacts.resolve(&association.scan_artifact_id)?;
        let report_artifact_id = self.artifacts.register(
            &association.canonical_project,
            &canonical_report,
            ArtifactKind::ReviewCsv,
        )?;
        self.current_review_artifact_ids
            .insert(canonical_report, report_artifact_id.clone());
        self.retry_associations
            .insert(report_artifact_id.clone(), association);
        Ok(report_artifact_id)
    }

    pub fn authorize_retry_selection(
        &self,
        projects_dir: &Path,
        request: RetrySelectionRequest,
    ) -> Result<ResolvedRetrySelection, ReportError> {
        match request.validate() {
            Ok(()) => {}
            Err(crate::contracts::ContractError::EmptyRetryItemIds)
            | Err(crate::contracts::ContractError::InvalidRetryItemId) => {
                return Err(ReportError::EmptyRetrySelection)
            }
            Err(_) => return Err(ReportError::RetryReportProjectMismatch),
        }
        let project_dir = resolve_project(projects_dir, &request.project_id)?;
        let report = self.artifacts.resolve(&request.report_artifact_id)?;
        let registered_report = self
            .artifacts
            .entries
            .get(&request.report_artifact_id)
            .ok_or(ReportError::UnknownArtifact)?;
        if registered_report.kind != ArtifactKind::ReviewCsv
            || registered_report.canonical_project != project_dir
        {
            return Err(ReportError::RetryReportProjectMismatch);
        }
        let association = self
            .retry_associations
            .get(&request.report_artifact_id)
            .ok_or(ReportError::MissingRetryAssociation)?;
        let output_dir = association
            .canonical_output_dir
            .canonicalize()
            .map_err(|_| ReportError::RetryReportProjectMismatch)?;
        if association.canonical_project != project_dir
            || output_dir != association.canonical_output_dir
            || report != output_dir.join(REVIEW_REPORT_NAME)
        {
            return Err(ReportError::RetryReportProjectMismatch);
        }
        let scan_jsonl = self.artifacts.resolve(&association.scan_artifact_id)?;
        let registered_scan = self
            .artifacts
            .entries
            .get(&association.scan_artifact_id)
            .ok_or(ReportError::UnknownArtifact)?;
        if registered_scan.kind != ArtifactKind::ScanJsonl
            || registered_scan.canonical_project != project_dir
            || !scan_jsonl.starts_with(&project_dir)
        {
            return Err(ReportError::RetryReportProjectMismatch);
        }
        let eligible = load_retry_eligibility(&report)?;
        let mut unknown = Vec::new();
        let mut blocked = Vec::new();
        let mut selected = Vec::new();
        for item_id in request.item_ids {
            match eligible.get(&item_id) {
                None => unknown.push(item_id),
                Some(true) => selected.push(item_id),
                Some(false) => blocked.push(item_id),
            }
        }
        if !unknown.is_empty() {
            return Err(ReportError::UnknownRetryItemIds(unknown.join(", ")));
        }
        if !blocked.is_empty() {
            return Err(ReportError::RetrySelectionNotAllowed(blocked.join(", ")));
        }
        Ok(ResolvedRetrySelection {
            project_dir,
            scan_jsonl,
            output_dir,
            item_ids: selected,
        })
    }

    /// Resolves a persisted review report back to the scan and translated output it owns.
    /// Unlike a selected retry, this intentionally does not inspect row eligibility: all
    /// already saved translations are reapplied by the sidecar without contacting an engine.
    pub fn authorize_reapply(
        &self,
        projects_dir: &Path,
        request: ReapplyReportRequest,
    ) -> Result<ResolvedRetrySelection, ReportError> {
        request
            .validate()
            .map_err(|_| ReportError::RetryReportProjectMismatch)?;
        let project_dir = resolve_project(projects_dir, &request.project_id)?;
        let report = self.artifacts.resolve(&request.report_artifact_id)?;
        let registered_report = self
            .artifacts
            .entries
            .get(&request.report_artifact_id)
            .ok_or(ReportError::UnknownArtifact)?;
        if registered_report.kind != ArtifactKind::ReviewCsv
            || registered_report.canonical_project != project_dir
        {
            return Err(ReportError::RetryReportProjectMismatch);
        }
        let association = self
            .retry_associations
            .get(&request.report_artifact_id)
            .ok_or(ReportError::MissingRetryAssociation)?;
        let output_dir = association
            .canonical_output_dir
            .canonicalize()
            .map_err(|_| ReportError::RetryReportProjectMismatch)?;
        if association.canonical_project != project_dir
            || output_dir != association.canonical_output_dir
            || report != output_dir.join(REVIEW_REPORT_NAME)
        {
            return Err(ReportError::RetryReportProjectMismatch);
        }
        let scan_jsonl = self.artifacts.resolve(&association.scan_artifact_id)?;
        let registered_scan = self
            .artifacts
            .entries
            .get(&association.scan_artifact_id)
            .ok_or(ReportError::UnknownArtifact)?;
        if registered_scan.kind != ArtifactKind::ScanJsonl
            || registered_scan.canonical_project != project_dir
            || !scan_jsonl.starts_with(&project_dir)
        {
            return Err(ReportError::RetryReportProjectMismatch);
        }
        Ok(ResolvedRetrySelection {
            project_dir,
            scan_jsonl,
            output_dir,
            item_ids: Vec::new(),
        })
    }

    pub fn prepare_apply(
        &mut self,
        projects_dir: &Path,
        request: PrepareApplyRequest,
    ) -> Result<ApplySummary, ReportError> {
        let projects_dir = projects_dir
            .canonicalize()
            .map_err(|_| ReportError::UnknownProject)?;
        let report = self.artifacts.resolve(&request.report_artifact_id)?;
        let registered_report = self
            .artifacts
            .entries
            .get(&request.report_artifact_id)
            .ok_or(ReportError::UnknownArtifact)?;
        let association = self
            .retry_associations
            .get(&request.report_artifact_id)
            .cloned()
            .ok_or(ReportError::MissingApplyAssociation)?;
        if registered_report.kind != ArtifactKind::ReviewCsv
            || association.canonical_project != registered_report.canonical_project
            || !association.canonical_project.starts_with(&projects_dir)
        {
            return Err(ReportError::MissingApplyAssociation);
        }
        let translated_dir = association
            .canonical_output_dir
            .canonicalize()
            .map_err(|_| ReportError::UnmanagedTranslatedDirectory)?;
        if !translated_dir.is_dir()
            || !translated_dir.starts_with(&association.canonical_project)
            || report != translated_dir.join(REVIEW_REPORT_NAME)
        {
            return Err(ReportError::UnmanagedTranslatedDirectory);
        }
        let scan_jsonl = self.artifacts.resolve(&association.scan_artifact_id)?;
        let game_root = registered_game_root(&scan_jsonl)?;
        let affected_files =
            register_translation_artifacts(&mut self.artifacts, &projects_dir, &translated_dir)?;
        let snapshot_id =
            secure_id("snapshot").map_err(|error| ReportError::Confirmation(error.to_string()))?;
        let manifest_path = projects_dir
            .join(".apply-snapshots")
            .join(&snapshot_id)
            .join("applied_manifest.json");
        let mut summary = ApplySummary::new(
            ApplyRequest {
                translated_dir,
                game_root,
            },
            manifest_path,
            affected_files,
        );
        let token = self
            .confirmations
            .issue(&summary)
            .map_err(|error| ReportError::Confirmation(error.to_string()))?;
        summary.confirmation_token = Some(token.clone());
        self.pending_apply.insert(
            token,
            PendingApply {
                summary: summary.clone(),
                projects_dir,
                snapshot_id,
            },
        );
        Ok(summary)
    }

    pub fn confirm_apply(
        &mut self,
        confirmation_token: &str,
        summary_hash: &str,
    ) -> Result<ApplyAuthorization, ConfirmationError> {
        let pending = self
            .pending_apply
            .remove(confirmation_token)
            .ok_or(ConfirmationError::UnknownToken)?;
        let summary = pending.summary;
        if summary.summary_hash != summary_hash {
            let _ = self.confirmations.consume(confirmation_token, &summary);
            return Err(ConfirmationError::Expired);
        }
        if self
            .validate_affected_files(&summary.affected_files)
            .is_err()
        {
            let _ = self.confirmations.consume(confirmation_token, &summary);
            return Err(ConfirmationError::Expired);
        }
        self.confirmations.consume(confirmation_token, &summary)?;
        let authorization_token = secure_id("apply")?;
        let snapshot = freeze_apply_snapshot(
            &pending.projects_dir,
            &pending.snapshot_id,
            &summary,
            &self.artifacts,
        )?;
        self.approved_apply.insert(
            authorization_token.clone(),
            ApprovedApply {
                confirmed: ConfirmedApply::from_sealed_snapshot(
                    ApplyRequest {
                        translated_dir: snapshot.snapshot_dir.clone(),
                        game_root: summary.game_root,
                    },
                    snapshot.manifest_path.clone(),
                    snapshot.manifest_sha256.clone(),
                ),
                snapshot_dir: snapshot.snapshot_dir,
                manifest_path: snapshot.manifest_path,
                manifest_sha256: snapshot.manifest_sha256,
                expected_files: snapshot.expected_files,
            },
        );
        Ok(ApplyAuthorization {
            authorization_token,
        })
    }

    pub fn consume_approved_apply(
        &mut self,
        authorization_token: &str,
    ) -> Result<ConfirmedApply, ConfirmationError> {
        self.consume_approved_apply_for_command(authorization_token)
            .map_err(|error| match error {
                ApprovedActionError::Confirmation(error) => error,
                ApprovedActionError::Validation(_) => ConfirmationError::Expired,
            })
    }

    pub fn consume_approved_apply_for_command(
        &mut self,
        authorization_token: &str,
    ) -> Result<ConfirmedApply, ApprovedActionError> {
        let approved = self
            .approved_apply
            .remove(authorization_token)
            .ok_or(ConfirmationError::UnknownToken)?;
        validate_frozen_snapshot_detailed(&approved)?;
        Ok(approved.confirmed)
    }

    pub fn prepare_restore(
        &mut self,
        request: PrepareRestoreRequest,
    ) -> Result<RestoreSummary, ReportError> {
        let manifest_path = self.artifacts.resolve(&request.manifest_artifact_id)?;
        let registered_manifest = self
            .artifacts
            .entries
            .get(&request.manifest_artifact_id)
            .ok_or(ReportError::UnknownArtifact)?;
        if registered_manifest.kind != ArtifactKind::Manifest {
            return Err(ReportError::InvalidManifest);
        }
        let manifest_bytes = fs::read(&manifest_path).map_err(|_| ReportError::InvalidManifest)?;
        let document: Value =
            serde_json::from_slice(&manifest_bytes).map_err(|_| ReportError::InvalidManifest)?;
        let entries = document
            .as_object()
            .and_then(|object| object.get("entries"))
            .and_then(Value::as_array)
            .ok_or(ReportError::InvalidManifest)?;
        let inputs = validated_restore_inputs(&document, entries)?;
        let mut summary = RestoreSummary {
            manifest_artifact_id: request.manifest_artifact_id,
            manifest_path,
            game_root: inputs.game_root.clone(),
            entry_count: entries.len(),
            summary_hash: String::new(),
            confirmation_token: None,
        };
        summary.summary_hash = restore_summary_hash(&summary);
        let binding = restore_binding_hash(&summary);
        let token = self
            .confirmations
            .issue_bound(&binding)
            .map_err(|error| ReportError::Confirmation(error.to_string()))?;
        summary.confirmation_token = Some(token.clone());
        self.pending_restore.insert(
            token,
            PendingRestore {
                summary: summary.clone(),
                projects_dir: registered_manifest.canonical_project.clone(),
                source_manifest_sha256: digest_hex(&manifest_bytes),
                inputs,
            },
        );
        Ok(summary)
    }

    pub fn confirm_restore(
        &mut self,
        confirmation_token: &str,
        summary_hash: &str,
    ) -> Result<ApplyAuthorization, ConfirmationError> {
        let pending = self
            .pending_restore
            .remove(confirmation_token)
            .ok_or(ConfirmationError::UnknownToken)?;
        let summary = pending.summary;
        if summary.summary_hash != summary_hash
            || self
                .artifacts
                .resolve(&summary.manifest_artifact_id)
                .is_err()
        {
            let _ = self
                .confirmations
                .consume_bound(confirmation_token, &restore_binding_hash(&summary));
            return Err(ConfirmationError::Expired);
        }
        let manifest_bytes =
            fs::read(&summary.manifest_path).map_err(|_| ConfirmationError::Expired)?;
        let document: Value =
            serde_json::from_slice(&manifest_bytes).map_err(|_| ConfirmationError::Expired)?;
        let entries = document
            .as_object()
            .and_then(|object| object.get("entries"))
            .and_then(Value::as_array)
            .ok_or(ConfirmationError::Expired)?;
        let inputs =
            validated_restore_inputs(&document, entries).map_err(|_| ConfirmationError::Expired)?;
        if digest_hex(&manifest_bytes) != pending.source_manifest_sha256 || inputs != pending.inputs
        {
            let _ = self
                .confirmations
                .consume_bound(confirmation_token, &restore_binding_hash(&summary));
            return Err(ConfirmationError::Expired);
        }
        self.confirmations
            .consume_bound(confirmation_token, &restore_binding_hash(&summary))?;
        let authorization_token = secure_id("restore")?;
        let approved = freeze_restore_snapshot(
            &pending.projects_dir,
            &authorization_token,
            &summary,
            &manifest_bytes,
            &inputs,
        )?;
        self.approved_restore
            .insert(authorization_token.clone(), approved);
        Ok(ApplyAuthorization {
            authorization_token,
        })
    }

    pub fn consume_approved_restore(
        &mut self,
        authorization_token: &str,
    ) -> Result<RestoreRequest, ConfirmationError> {
        self.consume_approved_restore_for_command(authorization_token)
            .map_err(|error| match error {
                ApprovedActionError::Confirmation(error) => error,
                ApprovedActionError::Validation(_) => ConfirmationError::Expired,
            })
    }

    pub fn consume_approved_restore_for_command(
        &mut self,
        authorization_token: &str,
    ) -> Result<RestoreRequest, ApprovedActionError> {
        let approved = self
            .approved_restore
            .remove(authorization_token)
            .ok_or(ConfirmationError::UnknownToken)?;
        validate_frozen_restore_snapshot_detailed(&approved)?;
        Ok(approved.request)
    }

    pub fn register_applied_manifest(
        &mut self,
        projects_dir: &Path,
        manifest: &Path,
    ) -> Result<String, ReportError> {
        let artifact_id =
            self.artifacts
                .register(projects_dir, manifest, ArtifactKind::Manifest)?;
        self.latest_manifest_artifact_id = Some(artifact_id.clone());
        Ok(artifact_id)
    }

    pub fn latest_manifest_artifact_id(&self) -> Result<String, ReportError> {
        self.latest_manifest_artifact_id
            .clone()
            .ok_or(ReportError::UnknownArtifact)
    }

    pub fn open_artifact(&self, artifact_id: &str) -> Result<PathBuf, ReportError> {
        self.artifacts.resolve(artifact_id)
    }

    fn validate_affected_files(
        &self,
        affected_files: &[AffectedArtifact],
    ) -> Result<(), ReportError> {
        for artifact in affected_files {
            self.artifacts.resolve(&artifact.artifact_id)?;
            if self.artifacts.fingerprint(&artifact.artifact_id)? != artifact.sha256 {
                return Err(ReportError::ArtifactChanged);
            }
        }
        Ok(())
    }

    fn current_review_artifact_id(
        &mut self,
        project_dir: &Path,
        report: &Path,
    ) -> Result<String, ReportError> {
        let canonical_project = project_dir
            .canonicalize()
            .map_err(|_| ReportError::UnknownProject)?;
        let canonical_report = report
            .canonicalize()
            .map_err(|_| ReportError::MissingReviewReport)?;
        if let Some(artifact_id) = self
            .current_review_artifact_ids
            .get(&canonical_report)
            .cloned()
        {
            if self
                .artifacts
                .entries
                .get(&artifact_id)
                .is_some_and(|registered| {
                    registered.kind == ArtifactKind::ReviewCsv
                        && registered.canonical_project == canonical_project
                })
                && self.artifacts.resolve(&artifact_id).ok().as_deref()
                    == Some(canonical_report.as_path())
            {
                return Ok(artifact_id);
            }
        }
        let artifact_id = self.artifacts.register(
            &canonical_project,
            &canonical_report,
            ArtifactKind::ReviewCsv,
        )?;
        self.current_review_artifact_ids
            .insert(canonical_report, artifact_id.clone());
        Ok(artifact_id)
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ReviewFilter {
    status: Option<String>,
}

impl ReviewFilter {
    pub fn parse_status(status: Option<String>) -> Result<Self, ReportError> {
        let normalized = status
            .map(|value| value.trim().to_ascii_lowercase())
            .filter(|value| !value.is_empty() && value != "todos");
        if normalized
            .as_deref()
            .is_some_and(|value| !ALLOWED_STATUSES.contains(&value))
        {
            return Err(ReportError::InvalidStatus);
        }
        Ok(Self { status: normalized })
    }
}

impl ArtifactRegistry {
    fn insert_persisted(
        &mut self,
        projects_dir: &Path,
        artifact: &RegisteredArtifactReference,
    ) -> Result<(), ReportError> {
        let canonical_path = artifact
            .path
            .canonicalize()
            .map_err(|_| ReportError::ArtifactChanged)?;
        if !canonical_path.is_file() {
            return Err(ReportError::ArtifactChanged);
        }
        let canonical_project = resolve_project(projects_dir, &artifact.project_id)?;
        if !canonical_path.starts_with(&canonical_project) {
            return Err(ReportError::ArtifactOutsideProject);
        }
        let actual = RegisteredArtifactReference::from_file(
            &artifact.artifact_id,
            &artifact.project_id,
            &artifact.kind,
            &canonical_path,
        )
        .map_err(|_| ReportError::ArtifactChanged)?;
        let expected_id = derive_persisted_artifact_id(
            projects_dir,
            &artifact.project_id,
            &artifact.kind,
            &canonical_path,
            &actual.sha256,
        )
        .ok_or(ReportError::UnknownArtifact)?;
        if actual.sha256 != artifact.sha256 || artifact.artifact_id != expected_id {
            return Err(ReportError::ArtifactChanged);
        }
        let runtime_kind =
            persisted_artifact_kind(&artifact.kind, &canonical_path).ok_or(ReportError::UnknownArtifact)?;
        self.entries.insert(
            expected_id.clone(),
            RegisteredArtifact {
                canonical_path,
                canonical_project,
                sha256: actual.sha256,
                kind: runtime_kind,
            },
        );
        Ok(())
    }

    fn register_or_reuse(
        &mut self,
        project_dir: &Path,
        artifact: &Path,
        kind: ArtifactKind,
    ) -> Result<String, ReportError> {
        let canonical_project = project_dir
            .canonicalize()
            .map_err(|_| ReportError::UnknownProject)?;
        let canonical_path = artifact
            .canonicalize()
            .map_err(|_| ReportError::UnknownArtifact)?;
        if !canonical_path.is_file() || !canonical_path.starts_with(&canonical_project) {
            return Err(ReportError::ArtifactOutsideProject);
        }
        let sha256 = file_sha256(&canonical_path)?;
        if let Some((artifact_id, _)) = self.entries.iter().find(|(_, registered)| {
            registered.canonical_path == canonical_path
                && registered.canonical_project == canonical_project
                && registered.sha256 == sha256
                && registered.kind == kind
        }) {
            return Ok(artifact_id.clone());
        }
        let id =
            secure_id("artifact").map_err(|error| ReportError::Confirmation(error.to_string()))?;
        self.entries.insert(
            id.clone(),
            RegisteredArtifact {
                canonical_path,
                canonical_project,
                sha256,
                kind,
            },
        );
        Ok(id)
    }

    pub fn register(
        &mut self,
        project_dir: &Path,
        artifact: &Path,
        kind: ArtifactKind,
    ) -> Result<String, ReportError> {
        let canonical_project = project_dir
            .canonicalize()
            .map_err(|_| ReportError::UnknownProject)?;
        let canonical_path = artifact
            .canonicalize()
            .map_err(|_| ReportError::UnknownArtifact)?;
        if !canonical_path.is_file() || !canonical_path.starts_with(&canonical_project) {
            return Err(ReportError::ArtifactOutsideProject);
        }
        let sha256 = file_sha256(&canonical_path)?;
        let id =
            secure_id("artifact").map_err(|error| ReportError::Confirmation(error.to_string()))?;
        self.entries.insert(
            id.clone(),
            RegisteredArtifact {
                canonical_path,
                canonical_project,
                sha256,
                kind,
            },
        );
        Ok(id)
    }

    pub fn resolve(&self, artifact_id: &str) -> Result<PathBuf, ReportError> {
        let registered = self
            .entries
            .get(artifact_id)
            .ok_or(ReportError::UnknownArtifact)?;
        let canonical_path = registered
            .canonical_path
            .canonicalize()
            .map_err(|_| ReportError::ArtifactChanged)?;
        if canonical_path != registered.canonical_path
            || !canonical_path.is_file()
            || !canonical_path.starts_with(&registered.canonical_project)
            || file_sha256(&canonical_path)? != registered.sha256
        {
            return Err(ReportError::ArtifactChanged);
        }
        Ok(canonical_path)
    }

    fn fingerprint(&self, artifact_id: &str) -> Result<String, ReportError> {
        let registered = self
            .entries
            .get(artifact_id)
            .ok_or(ReportError::UnknownArtifact)?;
        Ok(registered.sha256.clone())
    }
}

fn persisted_artifact_kind(kind: &str, path: &Path) -> Option<ArtifactKind> {
    if !matches_persisted_artifact_kind(kind, path) {
        return None;
    }
    Some(match kind {
        "scanJsonl" => ArtifactKind::ScanJsonl,
        "appliedManifest" | "restoreManifest" => ArtifactKind::Manifest,
        "translationCsv" | "translationReport" | "noTokensCsv" | "pendingReport" | "lowCostCsv"
        | "lowCostReport" => ArtifactKind::Report,
        _ => return None,
    })
}

pub fn load_review(projects_dir: &Path, request: ReviewRequest) -> Result<ReviewPage, ReportError> {
    let (_, report) = review_report_path(projects_dir, &request.project_id)?;
    load_review_from_path(&report, request)
}

fn load_review_from_path(report: &Path, request: ReviewRequest) -> Result<ReviewPage, ReportError> {
    let filter = ReviewFilter::parse_status(request.status)?;
    let mut reader = ReaderBuilder::new()
        .flexible(true)
        .from_path(report)
        .map_err(|error| ReportError::Csv(error.to_string()))?;
    let mut rows = reader
        .deserialize::<CsvReviewRow>()
        .map(|record| {
            record
                .map(ReviewRow::from)
                .map_err(|error| ReportError::Csv(error.to_string()))
        })
        .collect::<Result<Vec<_>, _>>()?;
    let counts = review_counts(&rows);
    if let Some(status) = filter.status {
        rows.retain(|row| row.status.trim().eq_ignore_ascii_case(&status));
    }
    rows.sort_by(|left, right| review_sort(left, right, request.sort_by));
    if request.sort_direction == SortDirection::Descending {
        rows.reverse();
    }
    let total = rows.len();
    let page_size = request.page_size.clamp(1, MAX_REVIEW_PAGE_SIZE);
    let start = usize::try_from(request.page)
        .unwrap_or(usize::MAX)
        .saturating_mul(usize::from(page_size));
    let rows = rows
        .into_iter()
        .skip(start)
        .take(usize::from(page_size))
        .collect();
    let total_pages = total.div_ceil(usize::from(page_size)) as u32;
    Ok(ReviewPage {
        rows,
        counts,
        total,
        page: request.page,
        page_size,
        total_pages,
        report_artifact_id: None,
    })
}

fn review_counts(rows: &[ReviewRow]) -> ReviewCounts {
    let mut counts = ReviewCounts::default();
    for row in rows {
        match row.status.trim().to_ascii_lowercase().as_str() {
            "tm_hit" => counts.tm_hit += 1,
            "llm" => counts.llm += 1,
            "pending" => counts.pending += 1,
            "needs_review" => counts.needs_review += 1,
            "failed" => counts.failed += 1,
            "skip" => counts.skip += 1,
            _ => {}
        }
    }
    counts
}

fn load_retry_eligibility(report: &Path) -> Result<BTreeMap<String, bool>, ReportError> {
    let mut reader = ReaderBuilder::new()
        .flexible(true)
        .from_path(report)
        .map_err(|error| ReportError::Csv(error.to_string()))?;
    let mut eligible = BTreeMap::new();
    for record in reader.deserialize::<CsvRetryEligibilityRow>() {
        let row = record.map_err(|error| ReportError::Csv(error.to_string()))?;
        if row.item_id.trim().is_empty() {
            continue;
        }
        let normalized = row.status.trim().to_ascii_lowercase();
        eligible.insert(
            row.item_id,
            matches!(normalized.as_str(), "failed" | "needs_review"),
        );
    }
    Ok(eligible)
}

pub fn review_report_path(
    projects_dir: &Path,
    project_id: &str,
) -> Result<(PathBuf, PathBuf), ReportError> {
    let project_dir = resolve_project(projects_dir, project_id)?;
    let report = project_dir.join("reports").join(REVIEW_REPORT_NAME);
    if !report.is_file() {
        return Err(ReportError::MissingReviewReport);
    }
    Ok((project_dir, report))
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ImportTranslationMemoryResult {
    pub imported: usize,
    pub duplicates: usize,
    pub invalid: usize,
    pub destination: PathBuf,
    pub provenance_path: PathBuf,
}

pub fn import_translation_memory(
    translation_memory_dir: &Path,
    source: &Path,
) -> Result<ImportTranslationMemoryResult, ReportError> {
    if !source.is_file() {
        return Err(ReportError::InvalidTranslationMemorySource);
    }
    fs::create_dir_all(translation_memory_dir)
        .map_err(|error| ReportError::TranslationMemoryIo(error.to_string()))?;
    let source_bytes =
        fs::read(source).map_err(|error| ReportError::TranslationMemoryIo(error.to_string()))?;
    let destination = translation_memory_dir.join("global.jsonl");
    let destination_key = destination
        .canonicalize()
        .unwrap_or_else(|_| destination.clone());
    let destination_lock = tm_import_lock(&destination_key);
    let _destination_guard = destination_lock
        .lock()
        .map_err(|_| ReportError::TranslationMemoryIo("translation memory lock poisoned".into()))?;
    let existing = if destination.exists() {
        fs::read_to_string(&destination)
            .map_err(|error| ReportError::TranslationMemoryIo(error.to_string()))?
    } else {
        String::new()
    };
    let mut known = valid_tm_records(existing.as_bytes());
    let mut imported = 0;
    let mut duplicates = 0;
    let mut invalid = 0;
    let mut additions = Vec::new();
    for line in source_bytes.split(|byte| *byte == b'\n') {
        if line.iter().all(u8::is_ascii_whitespace) {
            continue;
        }
        let line = std::str::from_utf8(line)
            .map_err(|error| ReportError::TranslationMemoryIo(error.to_string()))?;
        let line = line.trim_start_matches('\u{feff}').trim();
        let value: Value = match serde_json::from_str(line) {
            Ok(value) => value,
            Err(_) => {
                invalid += 1;
                continue;
            }
        };
        let Some(key) = translation_memory_key(&value) else {
            invalid += 1;
            continue;
        };
        if !known.insert(key) {
            duplicates += 1;
            continue;
        }
        additions.push(
            serde_json::to_string(&value)
                .map_err(|error| ReportError::TranslationMemoryIo(error.to_string()))?,
        );
        imported += 1;
    }
    if !additions.is_empty() {
        use std::io::Write;
        let mut target = fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(&destination)
            .map_err(|error| ReportError::TranslationMemoryIo(error.to_string()))?;
        for line in additions {
            writeln!(target, "{line}")
                .map_err(|error| ReportError::TranslationMemoryIo(error.to_string()))?;
        }
    }
    let provenance_path = translation_memory_dir.join("import-sources.jsonl");
    let canonical_source = source
        .canonicalize()
        .map_err(|error| ReportError::TranslationMemoryIo(error.to_string()))?;
    let canonical_destination = destination
        .canonicalize()
        .unwrap_or_else(|_| destination.clone());
    let existing_sources = fs::read_to_string(&provenance_path)
        .ok()
        .map(|contents| {
            contents
                .lines()
                .filter_map(|line| serde_json::from_str::<Value>(line).ok())
                .filter_map(|record| {
                    record
                        .get("source")
                        .and_then(Value::as_str)
                        .map(str::to_owned)
                })
                .collect::<BTreeSet<_>>()
        })
        .unwrap_or_default();
    if !existing_sources.contains(&canonical_source.to_string_lossy().into_owned()) {
        use std::io::Write;
        let record = serde_json::json!({
            "source": canonical_source,
            "destination": canonical_destination,
        });
        let mut provenance = fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(&provenance_path)
            .map_err(|error| ReportError::TranslationMemoryIo(error.to_string()))?;
        writeln!(
            provenance,
            "{}",
            serde_json::to_string(&record).expect("provenance serializes")
        )
        .map_err(|error| ReportError::TranslationMemoryIo(error.to_string()))?;
    }
    Ok(ImportTranslationMemoryResult {
        imported,
        duplicates,
        invalid,
        destination,
        provenance_path,
    })
}

fn tm_import_lock(destination: &Path) -> Arc<Mutex<()>> {
    let locks = TM_IMPORT_LOCKS.get_or_init(|| Mutex::new(BTreeMap::new()));
    let mut locks = locks.lock().expect("TM import lock registry poisoned");
    locks
        .entry(destination.to_owned())
        .or_insert_with(|| Arc::new(Mutex::new(())))
        .clone()
}

fn registered_game_root(scan_jsonl: &Path) -> Result<PathBuf, ReportError> {
    let contents =
        fs::read_to_string(scan_jsonl).map_err(|_| ReportError::InvalidRegisteredGameRoot)?;
    let mut roots = BTreeSet::new();
    for line in contents.lines().filter(|line| !line.trim().is_empty()) {
        let value: Value =
            serde_json::from_str(line).map_err(|_| ReportError::InvalidRegisteredGameRoot)?;
        let root = value
            .get("root")
            .and_then(Value::as_str)
            .filter(|root| !root.trim().is_empty())
            .ok_or(ReportError::InvalidRegisteredGameRoot)?;
        let root = Path::new(root)
            .canonicalize()
            .map_err(|_| ReportError::InvalidRegisteredGameRoot)?;
        if !root.is_dir() {
            return Err(ReportError::InvalidRegisteredGameRoot);
        }
        roots.insert(root);
    }
    match roots.len() {
        0 => Err(ReportError::InvalidRegisteredGameRoot),
        1 => Ok(roots.pop_first().expect("one registered root")),
        _ => Err(ReportError::AmbiguousApplyGameRoots),
    }
}

fn register_translation_artifacts(
    registry: &mut ArtifactRegistry,
    project_dir: &Path,
    directory: &Path,
) -> Result<Vec<AffectedArtifact>, ReportError> {
    let mut files = Vec::new();
    collect_files(directory, &mut files)?;
    let mut artifacts = Vec::new();
    for file in files {
        let name = file
            .file_name()
            .and_then(|name| name.to_str())
            .unwrap_or_default();
        if matches!(
            name,
            REVIEW_REPORT_NAME | "translation_report.md" | "applied_manifest.json"
        ) {
            continue;
        }
        let artifact_id = registry.register(project_dir, &file, ArtifactKind::Report)?;
        let relative_path = file
            .strip_prefix(directory)
            .map_err(|_| ReportError::ArtifactOutsideProject)?
            .to_owned();
        artifacts.push(AffectedArtifact {
            sha256: registry.fingerprint(&artifact_id)?,
            artifact_id,
            relative_path,
        });
    }
    artifacts.sort_by(|left, right| left.relative_path.cmp(&right.relative_path));
    Ok(artifacts)
}

fn collect_files(directory: &Path, files: &mut Vec<PathBuf>) -> Result<(), ReportError> {
    for entry in fs::read_dir(directory).map_err(|error| ReportError::Csv(error.to_string()))? {
        let path = entry
            .map_err(|error| ReportError::Csv(error.to_string()))?
            .path();
        if path.is_dir() {
            collect_files(&path, files)?;
        } else if path.is_file() {
            files.push(path);
        }
    }
    Ok(())
}

fn valid_tm_records(bytes: &[u8]) -> BTreeSet<String> {
    bytes
        .split(|byte| *byte == b'\n')
        .filter_map(|line| std::str::from_utf8(line).ok())
        .filter_map(|line| {
            serde_json::from_str::<Value>(line.trim_start_matches('\u{feff}').trim()).ok()
        })
        .filter_map(|value| translation_memory_key(&value))
        .collect()
}

fn translation_memory_key(value: &Value) -> Option<String> {
    let object = value.as_object()?;
    let source = object.get("source")?.as_str()?.trim();
    let target = object.get("target")?.as_str()?.trim();
    (!source.is_empty() && !target.is_empty()).then(|| format!("{source}\u{0}{target}"))
}

pub(crate) fn resolve_project(
    projects_dir: &Path,
    project_id: &str,
) -> Result<PathBuf, ReportError> {
    let project_component = Path::new(project_id);
    if project_id.trim().is_empty()
        || project_component.components().count() != 1
        || !matches!(
            project_component.components().next(),
            Some(Component::Normal(_))
        )
    {
        return Err(ReportError::InvalidProjectId);
    }
    let projects_dir = projects_dir
        .canonicalize()
        .map_err(|_| ReportError::UnknownProject)?;
    let project_dir = projects_dir
        .join(project_component)
        .canonicalize()
        .map_err(|_| ReportError::UnknownProject)?;
    if !project_dir.is_dir() || !project_dir.starts_with(projects_dir) {
        return Err(ReportError::UnknownProject);
    }
    Ok(project_dir)
}

fn file_sha256(path: &Path) -> Result<String, ReportError> {
    let mut file = fs::File::open(path).map_err(|_| ReportError::ArtifactChanged)?;
    let mut hasher = sha2::Sha256::new();
    let mut buffer = [0_u8; 64 * 1024];
    loop {
        let read = file
            .read(&mut buffer)
            .map_err(|_| ReportError::ArtifactChanged)?;
        if read == 0 {
            break;
        }
        hasher.update(&buffer[..read]);
    }
    let digest = hasher.finalize();
    Ok(digest.iter().map(|byte| format!("{byte:02x}")).collect())
}

fn review_sort(left: &ReviewRow, right: &ReviewRow, sort: ReviewSort) -> Ordering {
    match sort {
        ReviewSort::ItemId => left.item_id.cmp(&right.item_id),
        ReviewSort::Status => left.status.cmp(&right.status),
        ReviewSort::File => left.file.cmp(&right.file),
        ReviewSort::Line => match (
            left.line.trim().parse::<u64>(),
            right.line.trim().parse::<u64>(),
        ) {
            (Ok(left), Ok(right)) => left.cmp(&right),
            (Ok(_), Err(_)) => Ordering::Less,
            (Err(_), Ok(_)) => Ordering::Greater,
            (Err(_), Err(_)) => left.line.cmp(&right.line),
        },
    }
}

fn restore_summary_hash(summary: &RestoreSummary) -> String {
    #[derive(Serialize)]
    struct CanonicalRestore<'a> {
        manifest_artifact_id: &'a str,
        manifest_path: &'a PathBuf,
        game_root: &'a PathBuf,
        entry_count: usize,
    }
    let canonical = CanonicalRestore {
        manifest_artifact_id: &summary.manifest_artifact_id,
        manifest_path: &summary.manifest_path,
        game_root: &summary.game_root,
        entry_count: summary.entry_count,
    };
    digest_hex(&serde_json::to_vec(&canonical).expect("canonical restore summary serializes"))
}

fn validated_restore_inputs(
    document: &Value,
    entries: &[Value],
) -> Result<ValidatedRestoreInputs, ReportError> {
    let game_root = document
        .as_object()
        .and_then(|object| object.get("game_root"))
        .and_then(Value::as_str)
        .filter(|value| !value.trim().is_empty())
        .map(PathBuf::from)
        .ok_or(ReportError::InvalidManifest)?
        .canonicalize()
        .map_err(|_| ReportError::InvalidManifest)?;
    if !game_root.is_dir() || entries.is_empty() {
        return Err(ReportError::InvalidManifest);
    }

    let mut backups = BTreeMap::new();
    for entry in entries {
        let entry = entry.as_object().ok_or(ReportError::InvalidManifest)?;
        let relative = entry
            .get("file")
            .and_then(Value::as_str)
            .filter(|value| !value.is_empty())
            .map(Path::new)
            .ok_or(ReportError::InvalidManifest)?;
        if relative
            .components()
            .any(|component| !matches!(component, Component::Normal(_)))
        {
            return Err(ReportError::InvalidManifest);
        }
        let expected_hash = entry
            .get("sha256_before")
            .and_then(Value::as_str)
            .filter(|value| {
                value.len() == 64
                    && value.chars().all(|character| {
                        character.is_ascii_hexdigit() && !character.is_ascii_uppercase()
                    })
            })
            .ok_or(ReportError::InvalidManifest)?;
        let backup = entry
            .get("bak")
            .and_then(Value::as_str)
            .filter(|value| value.ends_with(".bak"))
            .map(PathBuf::from)
            .ok_or(ReportError::InvalidManifest)?
            .canonicalize()
            .map_err(|_| ReportError::InvalidManifest)?;
        let mut expected_backup = game_root.join(relative).into_os_string();
        expected_backup.push(".bak");
        let expected_backup = PathBuf::from(expected_backup)
            .canonicalize()
            .map_err(|_| ReportError::InvalidManifest)?;
        if !backup.is_file()
            || !backup.starts_with(&game_root)
            || backup != expected_backup
            || file_sha256(&backup)? != expected_hash
            || backups
                .insert(
                    relative.to_owned(),
                    ValidatedRestoreBackup {
                        path: backup,
                        sha256: expected_hash.to_owned(),
                    },
                )
                .is_some()
        {
            return Err(ReportError::InvalidManifest);
        }
    }

    Ok(ValidatedRestoreInputs { game_root, backups })
}

fn restore_binding_hash(summary: &RestoreSummary) -> String {
    digest_hex(format!("{}:{}", summary.manifest_artifact_id, summary.summary_hash).as_bytes())
}

fn digest_hex(bytes: &[u8]) -> String {
    sha2::Sha256::digest(bytes)
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

fn safe_validation_issue(
    file_identifier: Option<String>,
    rule: impl Into<String>,
    next_action: impl Into<String>,
) -> SafeValidationIssue {
    SafeValidationIssue {
        file_identifier,
        rule: rule.into(),
        next_action: next_action.into(),
    }
}

fn safe_path_identifier(path: &Path) -> String {
    path.to_string_lossy().replace('\\', "/")
}

fn safe_manifest_identifier(path: &Path) -> String {
    path.file_name()
        .map(|name| name.to_string_lossy().replace('\\', "/"))
        .unwrap_or_else(|| "applied_manifest.json".into())
}

fn safe_snapshot_file_identifier(path: &Path, backup_relative: bool) -> String {
    let relative = if backup_relative {
        path.strip_prefix("backups").unwrap_or(path)
    } else {
        path
    };
    safe_path_identifier(relative)
}

fn freeze_apply_snapshot(
    projects_dir: &Path,
    snapshot_id: &str,
    summary: &ApplySummary,
    registry: &ArtifactRegistry,
) -> Result<FrozenApplySnapshot, ConfirmationError> {
    let snapshots_dir = projects_dir.join(".apply-snapshots");
    if fs::create_dir_all(&snapshots_dir).is_err() {
        return Err(ConfirmationError::SnapshotFailed);
    }
    let snapshot_dir = snapshots_dir.join(snapshot_id);
    if fs::create_dir(&snapshot_dir).is_err() {
        return Err(ConfirmationError::SnapshotFailed);
    }
    let mut expected_files = BTreeMap::new();
    for artifact in &summary.affected_files {
        validate_snapshot_relative_path(&artifact.relative_path)?;
        if expected_files
            .insert(artifact.relative_path.clone(), artifact.sha256.clone())
            .is_some()
        {
            return Err(ConfirmationError::SnapshotFailed);
        }
        let source = registry
            .resolve(&artifact.artifact_id)
            .map_err(|_| ConfirmationError::Expired)?;
        let destination = snapshot_dir.join(&artifact.relative_path);
        let Some(parent) = destination.parent() else {
            return Err(ConfirmationError::SnapshotFailed);
        };
        if fs::create_dir_all(parent).is_err() || fs::copy(&source, &destination).is_err() {
            return Err(ConfirmationError::SnapshotFailed);
        }
        if file_sha256(&destination).ok().as_deref() != Some(&artifact.sha256) {
            return Err(ConfirmationError::Expired);
        }
        let mut permissions = fs::metadata(&destination)
            .map_err(|_| ConfirmationError::SnapshotFailed)?
            .permissions();
        permissions.set_readonly(true);
        fs::set_permissions(&destination, permissions)
            .map_err(|_| ConfirmationError::SnapshotFailed)?;
    }
    let manifest = SnapshotManifest {
        schema_version: 1,
        files: expected_files
            .iter()
            .map(|(relative_path, sha256)| SnapshotManifestFile {
                relative_path: relative_path.to_string_lossy().replace('\\', "/"),
                sha256: sha256.clone(),
            })
            .collect(),
    };
    let manifest_bytes =
        serde_json::to_vec(&manifest).map_err(|_| ConfirmationError::SnapshotFailed)?;
    let manifest_path = snapshot_dir.join("applied_manifest.json");
    if fs::write(&manifest_path, &manifest_bytes).is_err() {
        return Err(ConfirmationError::SnapshotFailed);
    }
    let snapshot_dir = snapshot_dir
        .canonicalize()
        .map_err(|_| ConfirmationError::SnapshotFailed)?;
    let manifest_path = manifest_path
        .canonicalize()
        .map_err(|_| ConfirmationError::SnapshotFailed)?;
    Ok(FrozenApplySnapshot {
        snapshot_dir,
        manifest_path,
        manifest_sha256: digest_hex(&manifest_bytes),
        expected_files,
    })
}

fn validate_frozen_snapshot_detailed(approved: &ApprovedApply) -> Result<(), SafeValidationIssue> {
    let manifest_path = approved.manifest_path.canonicalize().map_err(|_| {
        safe_validation_issue(
            Some(safe_manifest_identifier(&approved.manifest_path)),
            "o manifesto aprovado não está mais disponível",
            APPLY_REAUTHORIZE_ACTION,
        )
    })?;
    if manifest_path != approved.manifest_path || !manifest_path.is_file() {
        return Err(safe_validation_issue(
            Some(safe_manifest_identifier(&approved.manifest_path)),
            "o manifesto aprovado saiu do snapshot selado",
            APPLY_REAUTHORIZE_ACTION,
        ));
    }
    let manifest_bytes = fs::read(&manifest_path).map_err(|_| {
        safe_validation_issue(
            Some(safe_manifest_identifier(&manifest_path)),
            "o manifesto aprovado não pôde ser lido novamente",
            APPLY_REAUTHORIZE_ACTION,
        )
    })?;
    if digest_hex(&manifest_bytes) != approved.manifest_sha256 {
        return Err(safe_validation_issue(
            Some(safe_manifest_identifier(&manifest_path)),
            "o manifesto aprovado não corresponde mais ao hash selado",
            APPLY_REAUTHORIZE_ACTION,
        ));
    }
    let snapshot_dir = approved.snapshot_dir.canonicalize().map_err(|_| {
        safe_validation_issue(
            None,
            "a pasta do snapshot aprovado não está mais disponível",
            APPLY_REAUTHORIZE_ACTION,
        )
    })?;
    if snapshot_dir != approved.snapshot_dir || !snapshot_dir.is_dir() {
        return Err(safe_validation_issue(
            None,
            "a pasta do snapshot aprovado saiu do destino selado",
            APPLY_REAUTHORIZE_ACTION,
        ));
    }
    let mut actual_files = BTreeMap::new();
    collect_snapshot_files_detailed(
        &snapshot_dir,
        &snapshot_dir,
        &mut actual_files,
        safe_validation_issue(
            None,
            "o snapshot aprovado não pôde ser enumerado com segurança",
            APPLY_REAUTHORIZE_ACTION,
        ),
    )?;
    actual_files.remove(Path::new("applied_manifest.json"));
    compare_snapshot_files(
        &approved.expected_files,
        &actual_files,
        APPLY_REAUTHORIZE_ACTION,
        "o arquivo aprovado",
        false,
    )?;
    Ok(())
}

fn freeze_restore_snapshot(
    projects_dir: &Path,
    authorization_token: &str,
    summary: &RestoreSummary,
    source_manifest_bytes: &[u8],
    inputs: &ValidatedRestoreInputs,
) -> Result<ApprovedRestore, ConfirmationError> {
    let snapshots_dir = projects_dir.join(".restore-snapshots");
    fs::create_dir_all(&snapshots_dir).map_err(|_| ConfirmationError::SnapshotFailed)?;
    let snapshot_dir = snapshots_dir.join(authorization_token);
    fs::create_dir(&snapshot_dir).map_err(|_| ConfirmationError::SnapshotFailed)?;

    let mut expected_files = BTreeMap::new();
    let mut files = Vec::new();
    for (relative_path, backup) in &inputs.backups {
        validate_snapshot_relative_path(relative_path)?;
        let snapshot_relative = PathBuf::from("backups").join(relative_path);
        let destination = snapshot_dir.join(&snapshot_relative);
        let parent = destination
            .parent()
            .ok_or(ConfirmationError::SnapshotFailed)?;
        fs::create_dir_all(parent).map_err(|_| ConfirmationError::SnapshotFailed)?;
        fs::copy(&backup.path, &destination).map_err(|_| ConfirmationError::SnapshotFailed)?;
        if file_sha256(&destination).ok().as_deref() != Some(&backup.sha256) {
            return Err(ConfirmationError::Expired);
        }
        let mut permissions = fs::metadata(&destination)
            .map_err(|_| ConfirmationError::SnapshotFailed)?
            .permissions();
        permissions.set_readonly(true);
        fs::set_permissions(&destination, permissions)
            .map_err(|_| ConfirmationError::SnapshotFailed)?;
        expected_files.insert(snapshot_relative.clone(), backup.sha256.clone());
        files.push(RestoreSnapshotManifestFile {
            relative_path: relative_path.to_string_lossy().replace('\\', "/"),
            backup_relative_path: snapshot_relative.to_string_lossy().replace('\\', "/"),
            sha256: backup.sha256.clone(),
        });
    }
    let source_manifest_sha256 = digest_hex(source_manifest_bytes);
    let manifest = RestoreSnapshotManifest {
        schema_version: 1,
        source_manifest_sha256: source_manifest_sha256.clone(),
        game_root: inputs.game_root.clone(),
        files,
    };
    let manifest_bytes =
        serde_json::to_vec(&manifest).map_err(|_| ConfirmationError::SnapshotFailed)?;
    let manifest_path = snapshots_dir.join(format!("{authorization_token}.manifest.json"));
    fs::write(&manifest_path, &manifest_bytes).map_err(|_| ConfirmationError::SnapshotFailed)?;
    let snapshot_dir = snapshot_dir
        .canonicalize()
        .map_err(|_| ConfirmationError::SnapshotFailed)?;
    let manifest_path = manifest_path
        .canonicalize()
        .map_err(|_| ConfirmationError::SnapshotFailed)?;
    Ok(ApprovedRestore {
        request: RestoreRequest {
            manifest: manifest_path.clone(),
            manifest_sha256: digest_hex(&manifest_bytes),
            audit_manifest: summary.manifest_path.clone(),
        },
        snapshot_dir,
        manifest_path,
        manifest_sha256: digest_hex(&manifest_bytes),
        expected_files,
        source_manifest_path: summary.manifest_path.clone(),
        source_manifest_sha256,
    })
}

fn validate_frozen_restore_snapshot_detailed(
    approved: &ApprovedRestore,
) -> Result<(), SafeValidationIssue> {
    let manifest_path = approved.manifest_path.canonicalize().map_err(|_| {
        safe_validation_issue(
            Some(safe_manifest_identifier(&approved.manifest_path)),
            "o snapshot de restauração não está mais disponível",
            RESTORE_REAUTHORIZE_ACTION,
        )
    })?;
    if manifest_path != approved.manifest_path || !manifest_path.is_file() {
        return Err(safe_validation_issue(
            Some(safe_manifest_identifier(&approved.manifest_path)),
            "o snapshot de restauração saiu do destino selado",
            RESTORE_REAUTHORIZE_ACTION,
        ));
    }
    let manifest_bytes = fs::read(&manifest_path).map_err(|_| {
        safe_validation_issue(
            Some(safe_manifest_identifier(&manifest_path)),
            "o snapshot de restauração não pôde ser lido novamente",
            RESTORE_REAUTHORIZE_ACTION,
        )
    })?;
    if digest_hex(&manifest_bytes) != approved.manifest_sha256 {
        return Err(safe_validation_issue(
            Some(safe_manifest_identifier(&manifest_path)),
            "o snapshot de restauração não corresponde mais ao hash selado",
            RESTORE_REAUTHORIZE_ACTION,
        ));
    }
    let source_manifest_path = approved.source_manifest_path.canonicalize().map_err(|_| {
        safe_validation_issue(
            Some(safe_manifest_identifier(&approved.source_manifest_path)),
            "o manifesto de auditoria não está mais disponível",
            RESTORE_REAUTHORIZE_ACTION,
        )
    })?;
    if source_manifest_path != approved.source_manifest_path
        || digest_hex(&fs::read(&source_manifest_path).map_err(|_| {
            safe_validation_issue(
                Some(safe_manifest_identifier(&source_manifest_path)),
                "o manifesto de auditoria não pôde ser lido novamente",
                RESTORE_REAUTHORIZE_ACTION,
            )
        })?) != approved.source_manifest_sha256
    {
        return Err(safe_validation_issue(
            Some(safe_manifest_identifier(&source_manifest_path)),
            "o manifesto de auditoria foi alterado depois da confirmação",
            RESTORE_REAUTHORIZE_ACTION,
        ));
    }
    let snapshot_dir = approved.snapshot_dir.canonicalize().map_err(|_| {
        safe_validation_issue(
            None,
            "a pasta do snapshot de restauração não está mais disponível",
            RESTORE_REAUTHORIZE_ACTION,
        )
    })?;
    if snapshot_dir != approved.snapshot_dir || !snapshot_dir.is_dir() {
        return Err(safe_validation_issue(
            None,
            "a pasta do snapshot de restauração saiu do destino selado",
            RESTORE_REAUTHORIZE_ACTION,
        ));
    }
    let mut actual_files = BTreeMap::new();
    collect_snapshot_files_detailed(
        &snapshot_dir,
        &snapshot_dir,
        &mut actual_files,
        safe_validation_issue(
            None,
            "o snapshot de restauração não pôde ser enumerado com segurança",
            RESTORE_REAUTHORIZE_ACTION,
        ),
    )?;
    compare_snapshot_files(
        &approved.expected_files,
        &actual_files,
        RESTORE_REAUTHORIZE_ACTION,
        "o backup congelado",
        true,
    )?;
    Ok(())
}

fn collect_snapshot_files_detailed(
    snapshot_root: &Path,
    directory: &Path,
    files: &mut BTreeMap<PathBuf, String>,
    fallback_issue: SafeValidationIssue,
) -> Result<(), SafeValidationIssue> {
    let fallback_identifier = files
        .keys()
        .next()
        .map(|path| safe_snapshot_file_identifier(path, false));
    let next_action = fallback_issue.next_action.clone();
    for entry in fs::read_dir(directory).map_err(|_| {
        safe_validation_issue(
            fallback_identifier
                .clone()
                .or_else(|| fallback_issue.file_identifier.clone()),
            "o snapshot selado não pôde ser enumerado novamente",
            next_action.as_str(),
        )
    })? {
        let entry = entry.map_err(|_| {
            safe_validation_issue(
                fallback_identifier
                    .clone()
                    .or_else(|| fallback_issue.file_identifier.clone()),
                "o snapshot selado contém uma entrada que não pôde ser lida",
                next_action.as_str(),
            )
        })?;
        let file_type = entry.file_type().map_err(|_| {
            safe_validation_issue(
                fallback_identifier
                    .clone()
                    .or_else(|| fallback_issue.file_identifier.clone()),
                "o snapshot selado contém uma entrada com tipo inválido",
                next_action.as_str(),
            )
        })?;
        let path = entry.path();
        if file_type.is_symlink() {
            return Err(safe_validation_issue(
                path.strip_prefix(snapshot_root)
                    .ok()
                    .map(|relative| safe_snapshot_file_identifier(relative, false)),
                "o snapshot selado contém link ou junction não autorizado",
                next_action.as_str(),
            ));
        }
        if file_type.is_dir() {
            let canonical = path.canonicalize().map_err(|_| {
                safe_validation_issue(
                    path.strip_prefix(snapshot_root)
                        .ok()
                        .map(|relative| safe_snapshot_file_identifier(relative, false)),
                    "o diretório do snapshot selado não pôde ser validado",
                    next_action.as_str(),
                )
            })?;
            if !canonical.starts_with(snapshot_root) {
                return Err(safe_validation_issue(
                    path.strip_prefix(snapshot_root)
                        .ok()
                        .map(|relative| safe_snapshot_file_identifier(relative, false)),
                    "um diretório do snapshot selado saiu da raiz autorizada",
                    next_action.as_str(),
                ));
            }
            collect_snapshot_files_detailed(snapshot_root, &path, files, fallback_issue.clone())?;
            continue;
        }
        if !file_type.is_file() {
            return Err(safe_validation_issue(
                path.strip_prefix(snapshot_root)
                    .ok()
                    .map(|relative| safe_snapshot_file_identifier(relative, false)),
                "o snapshot selado contém uma entrada que não é arquivo",
                next_action.as_str(),
            ));
        }
        let canonical = path.canonicalize().map_err(|_| {
            safe_validation_issue(
                path.strip_prefix(snapshot_root)
                    .ok()
                    .map(|relative| safe_snapshot_file_identifier(relative, false)),
                "um arquivo do snapshot selado não pôde ser validado",
                next_action.as_str(),
            )
        })?;
        if !canonical.starts_with(snapshot_root) {
            return Err(safe_validation_issue(
                path.strip_prefix(snapshot_root)
                    .ok()
                    .map(|relative| safe_snapshot_file_identifier(relative, false)),
                "um arquivo do snapshot selado saiu da raiz autorizada",
                next_action.as_str(),
            ));
        }
        let relative_path = path
            .strip_prefix(snapshot_root)
            .map_err(|_| {
                safe_validation_issue(
                    None,
                    "o snapshot selado contém um caminho fora da raiz autorizada",
                    next_action.as_str(),
                )
            })?
            .to_owned();
        validate_snapshot_relative_path(&relative_path).map_err(|_| {
            safe_validation_issue(
                Some(safe_snapshot_file_identifier(&relative_path, false)),
                "o snapshot selado contém um caminho relativo inválido",
                next_action.as_str(),
            )
        })?;
        let sha256 = file_sha256(&path).map_err(|_| {
            safe_validation_issue(
                Some(safe_snapshot_file_identifier(&relative_path, false)),
                "um arquivo do snapshot selado não pôde ser lido novamente",
                next_action.as_str(),
            )
        })?;
        if files.insert(relative_path, sha256).is_some() {
            return Err(safe_validation_issue(
                None,
                "o snapshot selado contém caminhos duplicados",
                next_action.as_str(),
            ));
        }
    }
    Ok(())
}

fn compare_snapshot_files(
    expected_files: &BTreeMap<PathBuf, String>,
    actual_files: &BTreeMap<PathBuf, String>,
    next_action: &'static str,
    subject: &str,
    backup_relative: bool,
) -> Result<(), SafeValidationIssue> {
    for (relative_path, expected_sha256) in expected_files {
        let Some(actual_sha256) = actual_files.get(relative_path) else {
            return Err(safe_validation_issue(
                Some(safe_snapshot_file_identifier(
                    relative_path,
                    backup_relative,
                )),
                format!("{subject} não está mais disponível no snapshot selado"),
                next_action,
            ));
        };
        if actual_sha256 != expected_sha256 {
            return Err(safe_validation_issue(
                Some(safe_snapshot_file_identifier(
                    relative_path,
                    backup_relative,
                )),
                format!("{subject} não corresponde mais ao hash selado"),
                next_action,
            ));
        }
    }
    if let Some(extra) = actual_files
        .keys()
        .find(|path| !expected_files.contains_key(*path))
    {
        return Err(safe_validation_issue(
            Some(safe_snapshot_file_identifier(extra, backup_relative)),
            format!("{subject} extra apareceu no snapshot selado"),
            next_action,
        ));
    }
    Ok(())
}

fn validate_snapshot_relative_path(path: &Path) -> Result<(), ConfirmationError> {
    if path.as_os_str().is_empty()
        || path
            .components()
            .any(|component| !matches!(component, Component::Normal(_)))
    {
        return Err(ConfirmationError::SnapshotFailed);
    }
    Ok(())
}

#[derive(Debug, Deserialize)]
struct CsvReviewRow {
    item_id: String,
    status: String,
    file: String,
    line: String,
    source: String,
    translated: String,
    #[serde(default)]
    notes: String,
}

#[derive(Debug, Deserialize)]
struct CsvRetryEligibilityRow {
    item_id: String,
    status: String,
}

impl From<CsvReviewRow> for ReviewRow {
    fn from(row: CsvReviewRow) -> Self {
        Self {
            item_id: row.item_id,
            status: row.status,
            file: row.file,
            line: row.line,
            source: row.source,
            translated: row.translated,
            notes: row.notes,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::contracts::{derive_persisted_artifact_id, RegisteredArtifactReference};
    use std::fs;
    use std::path::PathBuf;

    fn workspace(name: &str) -> PathBuf {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join(".task-6-tests")
            .join(format!("{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root);
        fs::create_dir_all(&root).expect("create test workspace");
        root
    }

    struct Cleanup(PathBuf);

    impl Drop for Cleanup {
        fn drop(&mut self) {
            cleanup_workspace(&self.0);
        }
    }

    fn cleanup_workspace(root: &Path) {
        let parent = root.parent().map(Path::to_path_buf);
        let _ = fs::remove_dir_all(root);
        if let Some(parent) = parent {
            let _ = fs::remove_dir(parent);
        }
    }

    #[test]
    fn loads_bom_csv_with_status_filter_allowed_sort_and_bounded_page_size() {
        let root = workspace("review");
        let project = root.join("projects").join("game-1");
        let report_dir = project.join("reports");
        fs::create_dir_all(&report_dir).expect("create report directory");
        fs::write(
            report_dir.join("translation_report.csv"),
            "\u{feff}item_id,status,file,line,source,translated,notes\n2,llm,b.txt,2,ola,hello,\n1,tm_hit,a.txt,1,mundo,world,\n3,tm_hit,c.txt,3,tchau,bye,\n4,failed,d.txt,4,erro,error,\n5,pending,e.txt,5,aguarde,,\n6,skip,f.txt,6,pular,,economy\n7,needs_review,g.txt,7,revisar,,manual\n",
        )
        .expect("write csv fixture");

        let page = load_review(
            &root.join("projects"),
            ReviewRequest {
                project_id: "game-1".into(),
                status: Some("tm_hit".into()),
                sort_by: ReviewSort::ItemId,
                sort_direction: SortDirection::Ascending,
                page: 0,
                page_size: 999,
            },
        )
        .expect("load filtered review");

        assert_eq!(page.total, 2);
        assert_eq!(page.page_size, MAX_REVIEW_PAGE_SIZE);
        assert_eq!(page.counts.tm_hit, 2);
        assert_eq!(page.counts.llm, 1);
        assert_eq!(page.counts.failed, 1);
        assert_eq!(page.counts.pending, 1);
        assert_eq!(page.counts.needs_review, 1);
        assert_eq!(page.counts.skip, 1);
        assert_eq!(
            page.rows
                .iter()
                .map(|row| row.item_id.as_str())
                .collect::<Vec<_>>(),
            vec!["1", "3"]
        );
        cleanup_workspace(&root);
    }

    #[test]
    fn review_rejects_missing_project_report_and_unknown_status() {
        let root = workspace("missing");
        fs::create_dir_all(root.join("projects").join("game-1")).expect("create project");

        assert!(matches!(
            load_review(
                &root.join("projects"),
                ReviewRequest {
                    project_id: "game-1".into(),
                    status: None,
                    sort_by: ReviewSort::File,
                    sort_direction: SortDirection::Ascending,
                    page: 0,
                    page_size: 10,
                },
            ),
            Err(ReportError::MissingReviewReport)
        ));
        assert!(matches!(
            ReviewFilter::parse_status(Some("anything".into())),
            Err(ReportError::InvalidStatus)
        ));
        cleanup_workspace(&root);
    }

    #[test]
    fn artifact_ids_only_resolve_registered_canonical_files_inside_a_project() {
        let root = workspace("artifacts");
        let project = root.join("projects").join("game-1");
        fs::create_dir_all(&project).expect("create project");
        let artifact = project.join("reports").join("translation_report.csv");
        fs::create_dir_all(artifact.parent().expect("parent")).expect("create reports");
        fs::write(&artifact, "item_id,status\n1,llm\n").expect("write artifact");
        let outside = root.join("outside.csv");
        fs::write(&outside, "item_id,status\n2,llm\n").expect("write external fixture");

        let mut registry = ArtifactRegistry::default();
        let id = registry
            .register(&project, &artifact, ArtifactKind::ReviewCsv)
            .expect("register");
        assert_eq!(
            registry.resolve(&id).expect("resolve"),
            artifact.canonicalize().expect("canonical")
        );
        assert!(matches!(
            registry.resolve("C:/not-an-artifact.csv"),
            Err(ReportError::UnknownArtifact)
        ));
        assert!(matches!(
            registry.register(&project, &outside, ArtifactKind::ReviewCsv),
            Err(ReportError::ArtifactOutsideProject)
        ));
        fs::write(&artifact, "item_id,status\n1,changed\n")
            .expect("alter artifact after registration");
        assert!(matches!(
            registry.resolve(&id),
            Err(ReportError::ArtifactChanged)
        ));
        cleanup_workspace(&root);
    }

    #[test]
    fn preview_artifact_returns_bounded_text_for_registered_ids_only() {
        let root = workspace("preview-artifact");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let report = projects
            .join("game-1")
            .join("reports")
            .join(REVIEW_REPORT_NAME);
        fs::create_dir_all(report.parent().expect("report parent")).expect("create report dir");
        let mut report_bytes = b"<script>alert(1)</script>".to_vec();
        report_bytes.resize(MAX_ARTIFACT_PREVIEW_BYTES - 1, b'x');
        report_bytes.extend_from_slice("😀".as_bytes());
        fs::write(&report, report_bytes).expect("write report");
        let mut state = ReportState::default();
        let artifact_id = state
            .artifacts
            .register(
                report
                    .parent()
                    .expect("project report directory")
                    .parent()
                    .expect("project directory"),
                &report,
                ArtifactKind::ReviewCsv,
            )
            .expect("register artifact");

        let preview = state
            .preview_artifact(&artifact_id)
            .expect("preview registered artifact");

        assert_eq!(preview.artifact_id, artifact_id);
        assert!(preview.content.contains("<script>alert(1)</script>"));
        assert!(preview.truncated);
        assert!(preview.content.len() <= MAX_ARTIFACT_PREVIEW_BYTES);
        assert!(matches!(
            state.preview_artifact("C:/raw/path.csv"),
            Err(ReportError::UnknownArtifact)
        ));
        fs::write(&report, "item_id,status\n1,llm\n").expect("change report");
        assert!(matches!(
            state.preview_artifact(&artifact_id),
            Err(ReportError::ArtifactChanged)
        ));
    }

    #[test]
    fn persisted_artifact_id_is_rehydrated_for_preview_after_restart() {
        let root = workspace("rehydrate-artifact");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let project = projects.join("game-1");
        let artifact = project.join("reports").join("translation_report.csv");
        fs::create_dir_all(artifact.parent().expect("artifact parent"))
            .expect("create artifact directory");
        fs::write(&artifact, "item_id,status\nT1,llm\n").expect("write artifact");
        let mut reference =
            RegisteredArtifactReference::from_file("placeholder", "game-1", "translationCsv", &artifact)
                .expect("persisted fixture reference");
        let artifact_id = derive_persisted_artifact_id(
            &projects,
            &reference.project_id,
            &reference.kind,
            &reference.path,
            &reference.sha256,
        )
        .expect("derived persisted id");
        reference.artifact_id = artifact_id.clone();

        let state = ReportState::from_persisted_artifacts(&projects, &[reference])
            .expect("rehydrate validated artifact");
        let preview = state
            .preview_artifact(&artifact_id)
            .expect("preview by persisted id");

        assert_eq!(preview.artifact_id, artifact_id);
        assert!(preview.content.contains("T1,llm"));
    }

    #[test]
    fn persisted_artifact_rehydration_rejects_a_stale_hash() {
        let root = workspace("rehydrate-stale-artifact");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let project = projects.join("game-1");
        let artifact = project.join("reports").join("translation_report.csv");
        fs::create_dir_all(artifact.parent().expect("artifact parent"))
            .expect("create artifact directory");
        fs::write(&artifact, "item_id,status\nT1,llm\n").expect("write artifact");
        let mut reference = RegisteredArtifactReference::from_file(
            "placeholder",
            "game-1",
            "translationCsv",
            &artifact,
        )
        .expect("persisted fixture reference");
        reference.artifact_id = derive_persisted_artifact_id(
            &projects,
            &reference.project_id,
            &reference.kind,
            &reference.path,
            &reference.sha256,
        )
        .expect("derived persisted id");
        reference.sha256 = "0".repeat(64);

        assert!(matches!(
            ReportState::from_persisted_artifacts(&projects, &[reference]),
            Err(ReportError::ArtifactChanged)
        ));
    }

    #[test]
    fn persisted_artifact_rehydration_rejects_a_tampered_id() {
        let root = workspace("rehydrate-tampered-id");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let project = projects.join("game-1");
        let artifact = project.join("reports").join("translation_report.csv");
        fs::create_dir_all(artifact.parent().expect("artifact parent"))
            .expect("create artifact directory");
        fs::write(&artifact, "item_id,status\nT1,llm\n").expect("write artifact");
        let mut reference = RegisteredArtifactReference::from_file(
            "placeholder",
            "game-1",
            "translationCsv",
            &artifact,
        )
        .expect("persisted fixture reference");
        reference.artifact_id = derive_persisted_artifact_id(
            &projects,
            &reference.project_id,
            &reference.kind,
            &reference.path,
            &reference.sha256,
        )
        .expect("derived persisted id");
        reference.artifact_id = "artifact-persisted-tampered".into();

        assert!(matches!(
            ReportState::from_persisted_artifacts(&projects, &[reference]),
            Err(ReportError::UnknownArtifact | ReportError::ArtifactChanged)
        ));
    }

    #[test]
    fn persisted_artifact_rehydration_rejects_a_tampered_kind() {
        let root = workspace("rehydrate-tampered-kind");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let project = projects.join("game-1");
        let artifact = project.join("reports").join("translation_report.csv");
        fs::create_dir_all(artifact.parent().expect("artifact parent"))
            .expect("create artifact directory");
        fs::write(&artifact, "item_id,status\nT1,llm\n").expect("write artifact");
        let mut reference = RegisteredArtifactReference::from_file(
            "placeholder",
            "game-1",
            "translationCsv",
            &artifact,
        )
        .expect("persisted fixture reference");
        reference.artifact_id = derive_persisted_artifact_id(
            &projects,
            &reference.project_id,
            &reference.kind,
            &reference.path,
            &reference.sha256,
        )
        .expect("derived persisted id");
        reference.kind = "restoreManifest".into();

        assert!(matches!(
            ReportState::from_persisted_artifacts(&projects, &[reference]),
            Err(ReportError::UnknownArtifact | ReportError::ArtifactChanged)
        ));
    }

    #[test]
    fn review_rejects_project_id_traversal_and_sorts_line_numbers_numerically() {
        let root = workspace("review-traversal");
        let projects = root.join("projects");
        let report = projects
            .join("game-1")
            .join("reports")
            .join(REVIEW_REPORT_NAME);
        fs::create_dir_all(report.parent().expect("report parent")).expect("create report parent");
        fs::write(
            &report,
            "item_id,status,file,line,source,translated\na,llm,a.txt,10,a,a\nb,llm,b.txt,2,b,b\nc,llm,c.txt,not-a-number,c,c\n",
        )
        .expect("write report");
        assert!(matches!(
            load_review(
                &projects,
                ReviewRequest {
                    project_id: "../game-1".into(),
                    status: None,
                    sort_by: ReviewSort::Line,
                    sort_direction: SortDirection::Ascending,
                    page: 0,
                    page_size: 10,
                },
            ),
            Err(ReportError::InvalidProjectId)
        ));
        let page = load_review(
            &projects,
            ReviewRequest {
                project_id: "game-1".into(),
                status: None,
                sort_by: ReviewSort::Line,
                sort_direction: SortDirection::Ascending,
                page: 0,
                page_size: 10,
            },
        )
        .expect("load numeric order");
        assert_eq!(
            page.rows
                .iter()
                .map(|row| row.item_id.as_str())
                .collect::<Vec<_>>(),
            vec!["b", "a", "c"]
        );
        cleanup_workspace(&root);
    }

    #[test]
    fn review_authorizes_only_registered_scan_output_associations() {
        let root = workspace("review-retry-selection");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let project = projects.join("game-1");
        let report = project.join("traduzido").join(REVIEW_REPORT_NAME);
        fs::create_dir_all(report.parent().expect("report parent")).expect("create report dir");
        fs::write(
            &report,
            "item_id,status,file,line,source,translated,notes\n1,failed,a.txt,1,ola,,\n2,needs_review,b.txt,2,mundo,,\n3,llm,c.txt,3,tchau,bye,\n",
        )
        .expect("write report");
        let scan = project.join("scans").join("run-7.jsonl");
        fs::create_dir_all(scan.parent().expect("scan parent")).expect("create scan dir");
        fs::write(&scan, "{}\n").expect("write scan");
        let mut state = ReportState::default();
        let associated_report_artifact_id = state
            .register_retry_association(&projects, &scan, report.parent().expect("output"), &report)
            .expect("register retry association");
        let page = state
            .load_review(
                &projects,
                ReviewRequest {
                    project_id: "game-1".into(),
                    status: None,
                    sort_by: ReviewSort::ItemId,
                    sort_direction: SortDirection::Ascending,
                    page: 0,
                    page_size: 10,
                },
            )
            .expect("load review");
        let report_artifact_id = page.report_artifact_id.expect("report artifact id");
        assert_eq!(report_artifact_id, associated_report_artifact_id);

        let selection = state
            .authorize_retry_selection(
                &projects,
                crate::contracts::RetrySelectionRequest {
                    project_id: "game-1".into(),
                    report_artifact_id: report_artifact_id.clone(),
                    item_ids: vec!["2".into(), "1".into()],
                },
            )
            .expect("authorize selection");
        assert_eq!(
            selection.output_dir,
            project
                .join("traduzido")
                .canonicalize()
                .expect("canonical output dir")
        );
        assert_eq!(
            selection.scan_jsonl,
            scan.canonicalize().expect("canonical scan")
        );
        assert_eq!(
            selection.project_dir,
            project.canonicalize().expect("canonical project")
        );
        assert_eq!(selection.item_ids, vec!["2", "1"]);

        assert!(matches!(
            state.authorize_retry_selection(
                &projects,
                crate::contracts::RetrySelectionRequest {
                    project_id: "game-1".into(),
                    report_artifact_id: report_artifact_id.clone(),
                    item_ids: vec![],
                },
            ),
            Err(ReportError::EmptyRetrySelection)
        ));
        assert!(matches!(
            state.authorize_retry_selection(
                &projects,
                crate::contracts::RetrySelectionRequest {
                    project_id: "game-1".into(),
                    report_artifact_id: report_artifact_id.clone(),
                    item_ids: vec!["404".into()],
                },
            ),
            Err(ReportError::UnknownRetryItemIds(_))
        ));
        assert!(matches!(
            state.authorize_retry_selection(
                &projects,
                crate::contracts::RetrySelectionRequest {
                    project_id: "game-1".into(),
                    report_artifact_id: report_artifact_id.clone(),
                    item_ids: vec!["3".into()],
                },
            ),
            Err(ReportError::RetrySelectionNotAllowed(_))
        ));

        fs::write(&scan, "{\"changed\":true}\n").expect("alter registered scan");
        assert!(matches!(
            state.authorize_retry_selection(
                &projects,
                crate::contracts::RetrySelectionRequest {
                    project_id: "game-1".into(),
                    report_artifact_id,
                    item_ids: vec!["1".into()],
                },
            ),
            Err(ReportError::ArtifactChanged)
        ));

        fs::write(&scan, "{}\n").expect("restore scan fixture");
        fs::write(
            &report,
            "item_id,status,file,line,source,translated,notes\n1,failed,a.txt,1,alterado,,\n",
        )
        .expect("alter registered report");
        let changed_page = state
            .load_review(
                &projects,
                ReviewRequest {
                    project_id: "game-1".into(),
                    status: None,
                    sort_by: ReviewSort::ItemId,
                    sort_direction: SortDirection::Ascending,
                    page: 0,
                    page_size: 10,
                },
            )
            .expect("load changed report for review");
        assert!(matches!(
            state.authorize_retry_selection(
                &projects,
                crate::contracts::RetrySelectionRequest {
                    project_id: "game-1".into(),
                    report_artifact_id: changed_page
                        .report_artifact_id
                        .expect("changed report artifact id"),
                    item_ids: vec!["1".into()],
                },
            ),
            Err(ReportError::MissingRetryAssociation)
        ));
    }

    #[test]
    fn retry_rejects_unregistered_or_mismatched_scan_output_associations() {
        let root = workspace("review-retry-association-rejections");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let project = projects.join("game-1");
        let output = project.join("reports");
        let report = output.join(REVIEW_REPORT_NAME);
        let scan = project.join("scans").join("actual.jsonl");
        fs::create_dir_all(scan.parent().expect("scan parent")).expect("create scan dir");
        fs::create_dir_all(&output).expect("create output dir");
        fs::write(&scan, "{}\n").expect("write scan");
        fs::write(
            &report,
            "item_id,status,file,line,source,translated,notes\n1,failed,a.txt,1,ola,,\n",
        )
        .expect("write report");

        let mut state = ReportState::default();
        let page = state
            .load_review(
                &projects,
                ReviewRequest {
                    project_id: "game-1".into(),
                    status: None,
                    sort_by: ReviewSort::ItemId,
                    sort_direction: SortDirection::Ascending,
                    page: 0,
                    page_size: 10,
                },
            )
            .expect("load review");
        assert!(matches!(
            state.authorize_retry_selection(
                &projects,
                crate::contracts::RetrySelectionRequest {
                    project_id: "game-1".into(),
                    report_artifact_id: page.report_artifact_id.expect("report artifact id"),
                    item_ids: vec!["1".into()],
                },
            ),
            Err(ReportError::MissingRetryAssociation)
        ));

        let other_output = project.join("other-output");
        fs::create_dir_all(&other_output).expect("create mismatched output");
        assert!(matches!(
            state.register_retry_association(&projects, &scan, &other_output, &report),
            Err(ReportError::RetryReportProjectMismatch)
        ));
    }

    #[test]
    fn imports_translation_memory_by_copy_and_deduplicates_without_touching_source() {
        let root = workspace("tm");
        let source = root.join("legacy.jsonl");
        let tm_dir = root.join("app-data").join("translation-memory");
        fs::write(
            &source,
            "{\"source\":\"ola\",\"target\":\"hello\"}\n{\"source\":\"ola\",\"target\":\"hello\"}\n{\"source\":\"tchau\",\"target\":\"bye\"}\n",
        )
        .expect("write legacy tm");
        let source_before = fs::read(&source).expect("read source before import");

        let first = import_translation_memory(&tm_dir, &source).expect("import memory");
        let second = import_translation_memory(&tm_dir, &source).expect("deduplicate memory");

        assert_eq!(first.imported, 2);
        assert_eq!(first.duplicates, 1);
        assert_eq!(second.imported, 0);
        assert_eq!(second.duplicates, 3);
        assert_eq!(
            fs::read(&source).expect("read source after import"),
            source_before
        );
        assert!(tm_dir.join("global.jsonl").is_file());
        cleanup_workspace(&root);
    }

    #[test]
    fn changed_translated_artifact_invalidates_the_prepared_apply_confirmation() {
        let root = workspace("apply-artifact-change");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let translated = projects.join("game-1").join("translated");
        let scan = projects.join("game-1").join("scans").join("run-1.jsonl");
        let game = root.join("game");
        fs::create_dir_all(&translated).expect("create translated directory");
        fs::create_dir_all(scan.parent().expect("scan parent")).expect("create scan parent");
        fs::create_dir_all(&game).expect("create game directory");
        let translated_file = translated.join("data.txt");
        fs::write(&translated_file, "first translation").expect("write translated file");
        let report = translated.join(REVIEW_REPORT_NAME);
        fs::write(&report, "item_id,status\n1,llm\n").expect("write report");
        fs::write(&scan, serde_json::json!({ "root": game }).to_string()).expect("write scan");
        let mut state = ReportState::default();
        let report_artifact_id = state
            .register_retry_association(&projects, &scan, &translated, &report)
            .expect("register association");
        let summary = state
            .prepare_apply(&projects, PrepareApplyRequest { report_artifact_id })
            .expect("prepare apply");
        fs::write(translated_file, "changed after review").expect("change translated file");

        assert_eq!(
            state.confirm_apply(
                summary.confirmation_token.as_deref().expect("token"),
                &summary.summary_hash,
            ),
            Err(ConfirmationError::Expired)
        );
    }

    #[test]
    fn prepare_apply_resolves_only_the_registered_report_association() {
        let root = workspace("apply-registered-association");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let project = projects.join("game-1");
        let translated = project.join("translated");
        let report = translated.join(REVIEW_REPORT_NAME);
        let scan = project.join("scans").join("run-1.jsonl");
        let game = root.join("game");
        fs::create_dir_all(&translated).expect("create translated directory");
        fs::create_dir_all(scan.parent().expect("scan parent")).expect("create scan parent");
        fs::create_dir_all(&game).expect("create game directory");
        fs::write(translated.join("data.txt"), "approved translation").expect("write translation");
        fs::write(&report, "item_id,status\n1,llm\n").expect("write report");
        fs::write(
            &scan,
            format!(
                "{{\"root\":{}}}\n",
                serde_json::to_string(&game).expect("serialize root")
            ),
        )
        .expect("write scan");
        let mut state = ReportState::default();
        let report_artifact_id = state
            .register_retry_association(&projects, &scan, &translated, &report)
            .expect("register association");

        let summary = state
            .prepare_apply(
                &projects,
                crate::contracts::PrepareApplyRequest { report_artifact_id },
            )
            .expect("prepare from registered association");

        assert_eq!(
            summary.translated_dir,
            translated.canonicalize().expect("canonical output")
        );
        assert_eq!(
            summary.game_root,
            game.canonicalize().expect("canonical game")
        );
        assert!(matches!(
            state.prepare_apply(
                &projects,
                crate::contracts::PrepareApplyRequest {
                    report_artifact_id: game.to_string_lossy().into_owned(),
                },
            ),
            Err(ReportError::UnknownArtifact)
        ));
    }

    #[test]
    fn refreshed_retry_report_keeps_its_exact_originating_scan_association() {
        let root = workspace("retry-report-exact-reassociation");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let project = projects.join("game-1");
        let output = project.join("reports");
        let report = output.join(REVIEW_REPORT_NAME);
        let scan_one = project.join("scans").join("run-1.jsonl");
        let scan_two = project.join("scans").join("run-2.jsonl");
        let game_one = root.join("game-one");
        let game_two = root.join("game-two");
        fs::create_dir_all(&output).expect("create output");
        fs::create_dir_all(scan_one.parent().expect("scan parent")).expect("create scan parent");
        fs::create_dir_all(&game_one).expect("create first game");
        fs::create_dir_all(&game_two).expect("create second game");
        fs::write(output.join("data.txt"), "approved translation").expect("write translation");
        fs::write(
            &report,
            "item_id,status,file,line,source,translated,notes\n1,failed,data.txt,1,ola,,\n",
        )
        .expect("write original report");
        fs::write(
            &scan_one,
            serde_json::json!({ "root": game_one }).to_string(),
        )
        .expect("write first scan");
        fs::write(
            &scan_two,
            serde_json::json!({ "root": game_two }).to_string(),
        )
        .expect("write second scan");
        let mut state = ReportState::default();
        let originating_report_id = state
            .register_retry_association(&projects, &scan_one, &output, &report)
            .expect("register originating report");

        fs::write(
            &report,
            "item_id,status,file,line,source,translated,notes\n1,llm,data.txt,1,ola,hello,\n",
        )
        .expect("rewrite second managed report");
        let other_report_id = state
            .register_retry_association(&projects, &scan_two, &output, &report)
            .expect("register second managed report");
        let competing_summary = state
            .prepare_apply(
                &projects,
                PrepareApplyRequest {
                    report_artifact_id: other_report_id.clone(),
                },
            )
            .expect("prepare apply from second managed report");
        assert_eq!(
            competing_summary.game_root,
            game_two.canonicalize().expect("canonical second game")
        );

        let refreshed_report_id = state
            .register_retry_report_from_source(&originating_report_id, &report)
            .expect("register retry output with its exact source association");
        let reloaded = state
            .load_review(
                &projects,
                ReviewRequest {
                    project_id: "game-1".into(),
                    status: None,
                    sort_by: ReviewSort::ItemId,
                    sort_direction: SortDirection::Ascending,
                    page: 0,
                    page_size: 25,
                },
            )
            .expect("reload retry report");

        assert_ne!(refreshed_report_id, originating_report_id);
        assert_ne!(refreshed_report_id, other_report_id);
        assert_eq!(
            reloaded.report_artifact_id,
            Some(refreshed_report_id.clone())
        );
        let summary = state
            .prepare_apply(
                &projects,
                PrepareApplyRequest {
                    report_artifact_id: refreshed_report_id,
                },
            )
            .expect("prepare apply from originating retry output");
        assert_eq!(
            summary.game_root,
            game_one.canonicalize().expect("canonical first game")
        );
        let unchanged_competing_summary = state
            .prepare_apply(
                &projects,
                PrepareApplyRequest {
                    report_artifact_id: other_report_id,
                },
            )
            .expect("preserve second managed report association");
        assert_eq!(
            unchanged_competing_summary.game_root,
            game_two.canonicalize().expect("canonical second game")
        );
    }

    #[test]
    fn unmanaged_report_rewrite_back_to_old_hash_does_not_revive_stale_retry_association() {
        let root = workspace("review-stale-association-revival");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let project = projects.join("game-1");
        let output = project.join("reports");
        let report = output.join(REVIEW_REPORT_NAME);
        let scan = project.join("scans").join("run-1.jsonl");
        let game = root.join("game");
        fs::create_dir_all(&output).expect("create output");
        fs::create_dir_all(scan.parent().expect("scan parent")).expect("create scan parent");
        fs::create_dir_all(&game).expect("create game directory");
        fs::write(output.join("data.txt"), "approved translation").expect("write translation");
        fs::write(
            &report,
            "item_id,status,file,line,source,translated,notes\n1,llm,data.txt,1,ola,hello,\n",
        )
        .expect("write original managed report");
        fs::write(&scan, serde_json::json!({ "root": game }).to_string()).expect("write scan");

        let mut state = ReportState::default();
        let original_report_id = state
            .register_retry_association(&projects, &scan, &output, &report)
            .expect("register managed report");
        let original_summary = state
            .prepare_apply(
                &projects,
                PrepareApplyRequest {
                    report_artifact_id: original_report_id.clone(),
                },
            )
            .expect("prepare apply from original report");
        assert_eq!(
            original_summary.game_root,
            game.canonicalize().expect("canonical game")
        );

        fs::write(
            &report,
            "item_id,status,file,line,source,translated,notes\n1,failed,data.txt,1,ola,,\n",
        )
        .expect("rewrite report outside managed retry flow");
        let changed_page = state
            .load_review(
                &projects,
                ReviewRequest {
                    project_id: "game-1".into(),
                    status: None,
                    sort_by: ReviewSort::ItemId,
                    sort_direction: SortDirection::Ascending,
                    page: 0,
                    page_size: 25,
                },
            )
            .expect("load unmanaged rewrite");
        let changed_report_id = changed_page
            .report_artifact_id
            .expect("changed report artifact id");
        assert_ne!(changed_report_id, original_report_id);
        assert!(matches!(
            state.prepare_apply(
                &projects,
                PrepareApplyRequest {
                    report_artifact_id: changed_report_id,
                },
            ),
            Err(ReportError::MissingApplyAssociation)
        ));

        fs::write(
            &report,
            "item_id,status,file,line,source,translated,notes\n1,llm,data.txt,1,ola,hello,\n",
        )
        .expect("rewrite report back to original bytes");
        let reverted_page = state
            .load_review(
                &projects,
                ReviewRequest {
                    project_id: "game-1".into(),
                    status: None,
                    sort_by: ReviewSort::ItemId,
                    sort_direction: SortDirection::Ascending,
                    page: 0,
                    page_size: 25,
                },
            )
            .expect("load reverted unmanaged report");
        let reverted_report_id = reverted_page
            .report_artifact_id
            .expect("reverted report artifact id");

        assert_ne!(reverted_report_id, original_report_id);
        assert!(matches!(
            state.prepare_apply(
                &projects,
                PrepareApplyRequest {
                    report_artifact_id: reverted_report_id,
                },
            ),
            Err(ReportError::MissingApplyAssociation)
        ));
    }

    #[test]
    fn prepare_apply_rejects_a_known_report_without_a_managed_association() {
        let root = workspace("apply-missing-association");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let project = projects.join("game-1");
        let report = project.join("reports").join(REVIEW_REPORT_NAME);
        fs::create_dir_all(report.parent().expect("report parent")).expect("create report parent");
        fs::write(&report, "item_id,status\n1,llm\n").expect("write report");
        let mut state = ReportState::default();
        let report_artifact_id = state
            .artifacts
            .register(&project, &report, ArtifactKind::ReviewCsv)
            .expect("register report only");

        assert!(matches!(
            state.prepare_apply(&projects, PrepareApplyRequest { report_artifact_id },),
            Err(ReportError::MissingApplyAssociation)
        ));
    }

    #[test]
    fn registered_game_root_rejects_malformed_empty_and_multiple_canonical_roots() {
        let root = workspace("apply-invalid-registered-roots");
        let _cleanup = Cleanup(root.clone());
        let game_one = root.join("game-one");
        let game_two = root.join("game-two");
        fs::create_dir_all(&game_one).expect("create first game");
        fs::create_dir_all(&game_two).expect("create second game");
        let malformed = root.join("malformed.jsonl");
        let empty = root.join("empty.jsonl");
        let multiple = root.join("multiple.jsonl");
        fs::write(&malformed, "not-json\n").expect("write malformed scan");
        fs::write(&empty, "{\"root\":\"\"}\n").expect("write empty-root scan");
        fs::write(
            &multiple,
            format!(
                "{{\"root\":{}}}\n{{\"root\":{}}}\n",
                serde_json::to_string(&game_one).expect("serialize first root"),
                serde_json::to_string(&game_two).expect("serialize second root"),
            ),
        )
        .expect("write multi-root scan");

        assert!(matches!(
            registered_game_root(&malformed),
            Err(ReportError::InvalidRegisteredGameRoot)
        ));
        assert!(matches!(
            registered_game_root(&empty),
            Err(ReportError::InvalidRegisteredGameRoot)
        ));
        assert!(matches!(
            registered_game_root(&multiple),
            Err(ReportError::AmbiguousApplyGameRoots)
        ));
    }

    #[test]
    fn apply_uses_a_frozen_snapshot_when_source_changes_at_the_spawn_boundary() {
        use crate::commands::args::build_apply_args;

        let root = workspace("apply-snapshot");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let translated = projects.join("game-1").join("translated");
        let scan = projects.join("game-1").join("scans").join("run-1.jsonl");
        let game = root.join("game");
        fs::create_dir_all(&translated).expect("create translated directory");
        fs::create_dir_all(scan.parent().expect("scan parent")).expect("create scan parent");
        fs::create_dir_all(&game).expect("create game directory");
        let source = translated.join("data.txt");
        fs::write(&source, "approved bytes").expect("write source");
        let report = translated.join(REVIEW_REPORT_NAME);
        fs::write(&report, "item_id,status\n1,llm\n").expect("write report");
        fs::write(&scan, serde_json::json!({ "root": game }).to_string()).expect("write scan");
        let mut state = ReportState::default();
        let report_artifact_id = state
            .register_retry_association(&projects, &scan, &translated, &report)
            .expect("register association");
        let summary = state
            .prepare_apply(&projects, PrepareApplyRequest { report_artifact_id })
            .expect("prepare");
        let authorization = state
            .confirm_apply(
                summary.confirmation_token.as_deref().expect("token"),
                &summary.summary_hash,
            )
            .expect("confirm");
        fs::write(&source, "attacker bytes").expect("swap original at spawn boundary");

        let command = build_apply_args(
            &state
                .consume_approved_apply(&authorization.authorization_token)
                .expect("consume authorization"),
        );
        let snapshot = PathBuf::from(&command.args[2]);
        assert_ne!(snapshot, source.parent().expect("source parent"));
        assert_eq!(
            fs::read_to_string(snapshot.join("data.txt")).expect("read snapshot"),
            "approved bytes"
        );
        assert!(fs::metadata(snapshot.join("data.txt"))
            .expect("snapshot metadata")
            .permissions()
            .readonly());
        assert!(matches!(
            state.consume_approved_apply(&authorization.authorization_token),
            Err(ConfirmationError::UnknownToken)
        ));
    }

    #[test]
    fn apply_summary_names_the_manifest_created_by_the_authorized_snapshot() {
        use crate::commands::args::build_apply_args;

        let root = workspace("apply-authoritative-manifest");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let translated = projects.join("game-1").join("translated");
        let scan = projects.join("game-1").join("scans").join("run-1.jsonl");
        let game = root.join("game");
        fs::create_dir_all(&translated).expect("create translated directory");
        fs::create_dir_all(scan.parent().expect("scan parent")).expect("create scan parent");
        fs::create_dir_all(&game).expect("create game directory");
        fs::write(translated.join("data.txt"), "approved bytes").expect("write translation");
        let report = translated.join(REVIEW_REPORT_NAME);
        fs::write(&report, "item_id,status\n1,llm\n").expect("write report");
        fs::write(&scan, serde_json::json!({ "root": game }).to_string()).expect("write scan");
        let mut state = ReportState::default();
        let report_artifact_id = state
            .register_retry_association(&projects, &scan, &translated, &report)
            .expect("register association");
        let summary = state
            .prepare_apply(&projects, PrepareApplyRequest { report_artifact_id })
            .expect("prepare apply");
        let authorization = state
            .confirm_apply(
                summary.confirmation_token.as_deref().expect("token"),
                &summary.summary_hash,
            )
            .expect("confirm apply");
        let command = build_apply_args(
            &state
                .consume_approved_apply(&authorization.authorization_token)
                .expect("consume apply"),
        );
        let snapshot_dir = PathBuf::from(&command.args[2]);
        let approved_manifest = PathBuf::from(&command.args[6]);

        assert_eq!(
            summary.manifest_path,
            snapshot_dir.join("applied_manifest.json")
        );
        assert_eq!(summary.manifest_path, approved_manifest);
        assert!(summary.manifest_path.starts_with(
            projects
                .canonicalize()
                .expect("canonical projects")
                .join(".apply-snapshots")
        ));
    }

    #[test]
    fn registered_manifest_can_be_confirmed_once_and_consumed_for_restore() {
        let root = workspace("restore");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let game_root = root.join("game");
        let original = game_root.join("data.txt");
        let backup = game_root.join("data.txt.bak");
        fs::create_dir_all(&game_root).expect("create game root");
        fs::write(&original, "translated").expect("write current game file");
        fs::write(&backup, "original").expect("write backup");
        let manifest = projects
            .join("game-1")
            .join("apply-snapshot")
            .join("applied_manifest.json");
        fs::create_dir_all(manifest.parent().expect("manifest parent"))
            .expect("create manifest parent");
        fs::write(
            &manifest,
            serde_json::to_vec(&serde_json::json!({
                "game_root": game_root,
                "entries": [{
                    "file": "data.txt",
                    "bak": backup,
                    "sha256_before": digest_hex(b"original")
                }]
            }))
            .expect("serialize manifest"),
        )
        .expect("write manifest");
        let mut state = ReportState::default();
        let manifest_artifact_id = state
            .register_applied_manifest(&projects, &manifest)
            .expect("register manifest");
        let summary = state
            .prepare_restore(PrepareRestoreRequest {
                manifest_artifact_id,
            })
            .expect("prepare restore");
        let authorization = state
            .confirm_restore(
                summary
                    .confirmation_token
                    .as_deref()
                    .expect("restore token"),
                &summary.summary_hash,
            )
            .expect("confirm restore");
        let request = state
            .consume_approved_restore(&authorization.authorization_token)
            .expect("consume restore authorization");
        assert_eq!(
            request.audit_manifest,
            manifest.canonicalize().expect("canonical manifest")
        );
        assert_ne!(request.manifest, request.audit_manifest);
        assert!(request.manifest.is_file());
        assert!(matches!(
            state.consume_approved_restore(&authorization.authorization_token),
            Err(ConfirmationError::UnknownToken)
        ));
    }

    #[test]
    fn prepare_restore_rejects_a_backup_that_does_not_match_its_expected_hash() {
        let root = workspace("restore-backup-hash-before-confirmation");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let game_root = root.join("game");
        let original = game_root.join("data.txt");
        let backup = game_root.join("data.txt.bak");
        fs::create_dir_all(&game_root).expect("create game root");
        fs::write(&original, "translated").expect("write current game file");
        fs::write(&backup, "tampered backup").expect("write tampered backup");
        let manifest = projects
            .join("game-1")
            .join("translated")
            .join("applied_manifest.json");
        fs::create_dir_all(manifest.parent().expect("manifest parent"))
            .expect("create manifest parent");
        fs::write(
            &manifest,
            serde_json::to_vec(&serde_json::json!({
                "game_root": game_root,
                "entries": [{
                    "file": "data.txt",
                    "bak": backup,
                    "sha256_before": digest_hex(b"original")
                }]
            }))
            .expect("serialize manifest"),
        )
        .expect("write manifest");
        let mut state = ReportState::default();
        let manifest_artifact_id = state
            .register_applied_manifest(&projects, &manifest)
            .expect("register manifest");

        assert_eq!(
            state.prepare_restore(PrepareRestoreRequest {
                manifest_artifact_id,
            }),
            Err(ReportError::InvalidManifest)
        );
        assert_eq!(
            fs::read_to_string(original).expect("read game file"),
            "translated"
        );
    }

    #[test]
    fn confirm_restore_rejects_a_backup_mutated_after_the_review() {
        let root = workspace("restore-backup-hash-after-confirmation");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let game_root = root.join("game");
        let original = game_root.join("data.txt");
        let backup = game_root.join("data.txt.bak");
        fs::create_dir_all(&game_root).expect("create game root");
        fs::write(&original, "translated").expect("write current game file");
        fs::write(&backup, "original").expect("write backup");
        let manifest = projects
            .join("game-1")
            .join("translated")
            .join("applied_manifest.json");
        fs::create_dir_all(manifest.parent().expect("manifest parent"))
            .expect("create manifest parent");
        fs::write(
            &manifest,
            serde_json::to_vec(&serde_json::json!({
                "game_root": game_root,
                "entries": [{
                    "file": "data.txt",
                    "bak": backup,
                    "sha256_before": digest_hex(b"original")
                }]
            }))
            .expect("serialize manifest"),
        )
        .expect("write manifest");
        let mut state = ReportState::default();
        let manifest_artifact_id = state
            .register_applied_manifest(&projects, &manifest)
            .expect("register manifest");
        let summary = state
            .prepare_restore(PrepareRestoreRequest {
                manifest_artifact_id,
            })
            .expect("prepare restore");
        fs::write(&backup, "changed after review").expect("mutate backup");

        assert_eq!(
            state.confirm_restore(
                summary.confirmation_token.as_deref().expect("token"),
                &summary.summary_hash,
            ),
            Err(ConfirmationError::Expired)
        );
        assert_eq!(
            fs::read_to_string(original).expect("read game file"),
            "translated"
        );
    }

    #[test]
    fn confirmed_restore_uses_a_frozen_manifest_after_confirmation() {
        let root = workspace("restore-frozen-authority");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let game_root = root.join("game");
        let original = game_root.join("data.txt");
        let backup = game_root.join("data.txt.bak");
        fs::create_dir_all(&game_root).expect("create game root");
        fs::write(&original, "translated").expect("write current game file");
        fs::write(&backup, "original").expect("write backup");
        let manifest = projects
            .join("game-1")
            .join("translated")
            .join("applied_manifest.json");
        fs::create_dir_all(manifest.parent().expect("manifest parent"))
            .expect("create manifest parent");
        fs::write(
            &manifest,
            serde_json::to_vec(&serde_json::json!({
                "game_root": game_root,
                "entries": [{
                    "file": "data.txt",
                    "bak": backup,
                    "sha256_before": digest_hex(b"original")
                }]
            }))
            .expect("serialize manifest"),
        )
        .expect("write manifest");
        let mut state = ReportState::default();
        let manifest_artifact_id = state
            .register_applied_manifest(&projects, &manifest)
            .expect("register manifest");
        let summary = state
            .prepare_restore(PrepareRestoreRequest {
                manifest_artifact_id,
            })
            .expect("prepare restore");
        let authorization = state
            .confirm_restore(
                summary.confirmation_token.as_deref().expect("token"),
                &summary.summary_hash,
            )
            .expect("confirm restore");
        fs::write(&backup, "changed after confirmation").expect("mutate source backup");

        let request = state
            .consume_approved_restore(&authorization.authorization_token)
            .expect("consume sealed restore");
        assert_ne!(
            request.manifest,
            manifest.canonicalize().expect("canonical source manifest")
        );
        assert!(request.manifest.is_file());
    }

    #[test]
    fn restore_summary_seals_the_authoritative_game_root_from_the_manifest() {
        let root = workspace("restore-authoritative-root");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let game_root = root.join("game");
        let original = game_root.join("data").join("items.json");
        let backup = game_root.join("data").join("items.json.bak");
        fs::create_dir_all(original.parent().expect("original parent"))
            .expect("create game data directory");
        fs::write(&original, "translated").expect("write current game file");
        fs::write(&backup, "original").expect("write backup");
        let manifest = projects
            .join("game-1")
            .join("translated")
            .join("applied_manifest.json");
        fs::create_dir_all(manifest.parent().expect("manifest parent"))
            .expect("create manifest parent");
        fs::write(
            &manifest,
            serde_json::to_vec(&serde_json::json!({
                "game_root": game_root,
                "entries": [{
                    "file": "data/items.json",
                    "bak": backup,
                    "sha256_before": digest_hex(b"original")
                }]
            }))
            .expect("serialize manifest"),
        )
        .expect("write manifest");
        let mut state = ReportState::default();
        let manifest_artifact_id = state
            .register_applied_manifest(&projects, &manifest)
            .expect("register manifest");

        let summary = state
            .prepare_restore(PrepareRestoreRequest {
                manifest_artifact_id,
            })
            .expect("prepare restore");

        assert_eq!(
            summary.game_root,
            game_root.canonicalize().expect("canonical game root")
        );
    }

    #[test]
    fn restore_rejects_a_manifest_whose_backup_target_is_outside_the_declared_root() {
        let root = workspace("restore-outside-root");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let game_root = root.join("game");
        let outside_backup = root.join("other-game").join("data.txt.bak");
        fs::create_dir_all(&game_root).expect("create game root");
        fs::create_dir_all(outside_backup.parent().expect("backup parent"))
            .expect("create outside directory");
        fs::write(&outside_backup, "original").expect("write outside backup");
        let manifest = projects
            .join("game-1")
            .join("translated")
            .join("applied_manifest.json");
        fs::create_dir_all(manifest.parent().expect("manifest parent"))
            .expect("create manifest parent");
        fs::write(
            &manifest,
            serde_json::to_vec(&serde_json::json!({
                "game_root": game_root,
                "entries": [{
                    "file": "data.txt",
                    "bak": outside_backup,
                    "sha256_before": digest_hex(b"original")
                }]
            }))
            .expect("serialize manifest"),
        )
        .expect("write manifest");
        let mut state = ReportState::default();
        let manifest_artifact_id = state
            .register_applied_manifest(&projects, &manifest)
            .expect("register manifest");

        assert_eq!(
            state.prepare_restore(PrepareRestoreRequest {
                manifest_artifact_id,
            }),
            Err(ReportError::InvalidManifest)
        );
    }

    #[test]
    fn concurrent_tm_imports_are_deduplicated_and_record_sources() {
        let root = workspace("tm-concurrent");
        let _cleanup = Cleanup(root.clone());
        let source = root.join("legacy.jsonl");
        let destination = root.join("app-data").join("translation-memory");
        fs::write(&source, "{\"source\":\"ola\",\"target\":\"hello\"}\n").expect("write source");
        let start = std::sync::Arc::new(std::sync::Barrier::new(2));
        let mut workers = Vec::new();
        for _ in 0..2 {
            let start = start.clone();
            let source = source.clone();
            let destination = destination.clone();
            workers.push(std::thread::spawn(move || {
                start.wait();
                import_translation_memory(&destination, &source).expect("concurrent import")
            }));
        }
        let results = workers
            .into_iter()
            .map(|worker| worker.join().expect("join worker"))
            .collect::<Vec<_>>();
        assert_eq!(
            results.iter().map(|result| result.imported).sum::<usize>(),
            1
        );
        assert_eq!(
            fs::read_to_string(destination.join("global.jsonl"))
                .expect("read destination")
                .lines()
                .count(),
            1
        );
        let provenance =
            fs::read_to_string(destination.join("import-sources.jsonl")).expect("read provenance");
        assert_eq!(provenance.lines().count(), 1);
        let record: Value = serde_json::from_str(provenance.trim()).expect("parse provenance");
        assert_eq!(
            record["source"],
            source
                .canonicalize()
                .expect("canonical source")
                .to_string_lossy()
                .as_ref()
        );
    }
    #[test]
    fn links_an_existing_translated_directory_to_its_single_project_scan() {
        let root = workspace("existing-translated-directory");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let project = projects.join("lulumachi");
        let translated = project.join("traduzido");
        let report = translated.join(REVIEW_REPORT_NAME);
        let scan = project.join("scan").join("run.jsonl");
        let game = root.join("game");
        fs::create_dir_all(&translated).expect("create translated directory");
        fs::create_dir_all(scan.parent().expect("scan parent")).expect("create scan directory");
        fs::create_dir_all(&game).expect("create game directory");
        fs::write(translated.join("data.txt"), "approved translation").expect("write translation");
        fs::write(&report, "item_id,status\n1,llm\n").expect("write report");
        fs::write(&scan, serde_json::json!({ "root": game }).to_string())
            .expect("write scan");

        let mut state = ReportState::default();
        let linked = state
            .link_existing_translated_directory(&projects, &translated, None)
            .expect("link existing output");

        assert_eq!(linked.project_id, "lulumachi");
        assert!(state
            .prepare_apply(
                &projects,
                PrepareApplyRequest {
                    report_artifact_id: linked.report_artifact_id,
                },
            )
            .is_ok());
    }
    /// `start_scan_job` passa `--out <projeto>/scan` e o extrator anexa as
    /// extensoes, produzindo `<projeto>/scan.jsonl` — nunca uma pasta `scan/`.
    /// A deteccao automatica so lia `read_dir(<projeto>/scan)`, entao falhava
    /// em todo projeto gerado pelo proprio aplicativo e obrigava o usuario a
    /// apontar o arquivo a mao para liberar a revisao.
    #[test]
    fn links_an_existing_translated_directory_to_the_scan_the_app_itself_writes() {
        let root = workspace("existing-translated-directory-flat-scan");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let project = projects.join("lulumachi");
        let translated = project.join("traduzido");
        let report = translated.join(REVIEW_REPORT_NAME);
        let scan = project.join("scan.jsonl");
        let game = root.join("game");
        fs::create_dir_all(&translated).expect("create translated directory");
        fs::create_dir_all(&game).expect("create game directory");
        fs::write(&report, "item_id,status
1,llm
").expect("write report");
        fs::write(&scan, serde_json::json!({ "root": game }).to_string()).expect("write scan");
        // Irmaos que o extrator sempre grava ao lado do .jsonl nao podem
        // tornar a deteccao ambigua.
        fs::write(project.join("scan.csv"), "item_id
").expect("write scan csv");
        fs::write(project.join("scan.summary.md"), "# resumo
").expect("write summary");

        let mut state = ReportState::default();
        let linked = state
            .link_existing_translated_directory(&projects, &translated, None)
            .expect("link existing output");

        assert_eq!(linked.project_id, "lulumachi");
    }
    /// Um projeto pode ter uma varredura parcial da primeira tentativa e uma
    /// completa feita depois. Escolher pelo nome pegava a parcial, e reapply
    /// e retry abortavam com "o scan atual nao contem metadados para
    /// arquivos do relatorio" — sem meio de trocar a varredura ja vinculada.
    #[test]
    fn links_the_scan_that_actually_covers_the_report_not_the_first_by_name() {
        let root = workspace("existing-translated-directory-partial-scan");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let project = projects.join("lulumachi");
        let translated = project.join("traduzido");
        let report = translated.join(REVIEW_REPORT_NAME);
        let game = root.join("game");
        fs::create_dir_all(&translated).expect("create translated directory");
        fs::create_dir_all(&game).expect("create game directory");
        // O CSV grava separador do Windows; a comparacao precisa normalizar.
        fs::write(
            &report,
            "item_id,status,file\n1,llm,www\\data\\Map001.json\n2,llm,www\\data\\Map007.json\n",
        )
        .expect("write report");
        // Parcial: cobre so Map001, mas vence pelo nome canonico.
        fs::write(
            project.join("scan.jsonl"),
            serde_json::json!({ "root": game, "file": "www\\data\\Map001.json" }).to_string(),
        )
        .expect("write partial scan");
        // Completa: cobre os dois arquivos citados no relatorio.
        let full = project.join("scan_full_reapply.jsonl");
        fs::write(
            &full,
            format!(
                "{}\n{}\n",
                serde_json::json!({ "root": game, "file": "www\\data\\Map001.json" }),
                serde_json::json!({ "root": game, "file": "www\\data\\Map007.json" }),
            ),
        )
        .expect("write full scan");

        let chosen = resolve_project_scan(&project, None, &report).expect("resolve scan");

        assert_eq!(chosen, full.canonicalize().expect("canonical full scan"));

        // Uma escolha explicita continua mandando, mesmo sem cobrir tudo.
        let partial = project.join("scan.jsonl");
        let canonical_project = project.canonicalize().expect("canonical project");
        assert_eq!(
            resolve_project_scan(&canonical_project, Some(&partial), &report)
                .expect("explicit scan"),
            partial.canonicalize().expect("canonical partial scan")
        );

        let mut state = ReportState::default();
        assert_eq!(
            state
                .link_existing_translated_directory(&projects, &translated, None)
                .expect("link existing output")
                .project_id,
            "lulumachi"
        );
    }
}
