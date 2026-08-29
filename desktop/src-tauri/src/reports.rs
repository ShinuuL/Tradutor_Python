use crate::commands::args::{ApplyRequest, ConfirmedApply};
use crate::confirmation::{AffectedArtifact, ApplySummary, ConfirmationError, ConfirmationStore};
use crate::contracts::PrepareRestoreRequest;
use csv::ReaderBuilder;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use sha2::Digest;
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Component, Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use thiserror::Error;

pub const MAX_REVIEW_PAGE_SIZE: u16 = 100;
const REVIEW_REPORT_NAME: &str = "translation_report.csv";
const ALLOWED_STATUSES: &[&str] = &["tm_hit", "llm", "needs_review", "failed", "pending", "skip"];
static ARTIFACT_NONCE: AtomicU64 = AtomicU64::new(1);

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
    pub total: usize,
    pub page: u32,
    pub page_size: u16,
    pub total_pages: u32,
    pub report_artifact_id: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct RestoreSummary {
    pub manifest_artifact_id: String,
    pub manifest_path: PathBuf,
    pub entry_count: usize,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ApplyAuthorization {
    pub authorization_token: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ArtifactKind {
    ReviewCsv,
    Manifest,
    Report,
}

#[derive(Debug, Clone)]
struct RegisteredArtifact {
    canonical_path: PathBuf,
    canonical_project: PathBuf,
    sha256: String,
    _kind: ArtifactKind,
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
    #[error("manifest is not a valid JSON object")]
    InvalidManifest,
}

#[derive(Debug, Default)]
pub struct ReportState {
    artifacts: ArtifactRegistry,
    confirmations: ConfirmationStore,
    pending_apply: BTreeMap<String, ApplySummary>,
    approved_apply: BTreeMap<String, ApprovedApply>,
}

#[derive(Debug)]
struct ApprovedApply {
    confirmed: ConfirmedApply,
    affected_files: Vec<AffectedArtifact>,
}

impl ReportState {
    pub fn load_review(
        &mut self,
        projects_dir: &Path,
        request: ReviewRequest,
    ) -> Result<ReviewPage, ReportError> {
        let mut page = load_review(projects_dir, request.clone())?;
        let (project_dir, report) = review_report_path(projects_dir, &request.project_id)?;
        page.report_artifact_id = Some(self.artifacts.register(
            &project_dir,
            &report,
            ArtifactKind::ReviewCsv,
        )?);
        Ok(page)
    }

    pub fn prepare_apply(
        &mut self,
        projects_dir: &Path,
        request: ApplyRequest,
    ) -> Result<ApplySummary, ReportError> {
        let projects_dir = projects_dir
            .canonicalize()
            .map_err(|_| ReportError::UnknownProject)?;
        let translated_dir = request
            .translated_dir
            .canonicalize()
            .map_err(|_| ReportError::UnmanagedTranslatedDirectory)?;
        if !translated_dir.is_dir() || !translated_dir.starts_with(&projects_dir) {
            return Err(ReportError::UnmanagedTranslatedDirectory);
        }
        let game_root = request
            .game_root
            .canonicalize()
            .map_err(|_| ReportError::InvalidGameRoot)?;
        if !game_root.is_dir() {
            return Err(ReportError::InvalidGameRoot);
        }
        let affected_files =
            register_translation_artifacts(&mut self.artifacts, &projects_dir, &translated_dir)?;
        let manifest_path = translated_dir.join("applied_manifest.json");
        let mut summary = ApplySummary::new(
            ApplyRequest {
                translated_dir,
                game_root,
            },
            manifest_path,
            affected_files,
        );
        let token = self.confirmations.issue(&summary);
        summary.confirmation_token = Some(token.clone());
        self.pending_apply.insert(token, summary.clone());
        Ok(summary)
    }

    pub fn confirm_apply(
        &mut self,
        confirmation_token: &str,
        summary_hash: &str,
    ) -> Result<ApplyAuthorization, ConfirmationError> {
        let summary = self
            .pending_apply
            .remove(confirmation_token)
            .ok_or(ConfirmationError::UnknownToken)?;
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
        let confirmed = self.confirmations.consume(confirmation_token, &summary)?;
        let authorization_token = opaque_id("apply");
        self.approved_apply.insert(
            authorization_token.clone(),
            ApprovedApply {
                confirmed,
                affected_files: summary.affected_files,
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
        let approved = self
            .approved_apply
            .remove(authorization_token)
            .ok_or(ConfirmationError::UnknownToken)?;
        self.validate_affected_files(&approved.affected_files)
            .map_err(|_| ConfirmationError::Expired)?;
        Ok(approved.confirmed)
    }

    pub fn prepare_restore(
        &self,
        request: PrepareRestoreRequest,
    ) -> Result<RestoreSummary, ReportError> {
        let manifest_path = self.artifacts.resolve(&request.manifest_artifact_id)?;
        let document: Value = serde_json::from_slice(
            &fs::read(&manifest_path).map_err(|_| ReportError::InvalidManifest)?,
        )
        .map_err(|_| ReportError::InvalidManifest)?;
        let entries = document
            .as_object()
            .and_then(|object| object.get("entries"))
            .and_then(Value::as_array)
            .ok_or(ReportError::InvalidManifest)?;
        Ok(RestoreSummary {
            manifest_artifact_id: request.manifest_artifact_id,
            manifest_path,
            entry_count: entries.len(),
        })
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
        let id = opaque_id("artifact");
        self.entries.insert(
            id.clone(),
            RegisteredArtifact {
                canonical_path,
                canonical_project,
                sha256,
                _kind: kind,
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

pub fn load_review(projects_dir: &Path, request: ReviewRequest) -> Result<ReviewPage, ReportError> {
    let project_dir = resolve_project(projects_dir, &request.project_id)?;
    let report = project_dir.join("reports").join(REVIEW_REPORT_NAME);
    if !report.is_file() {
        return Err(ReportError::MissingReviewReport);
    }
    let filter = ReviewFilter::parse_status(request.status)?;
    let mut reader = ReaderBuilder::new()
        .flexible(true)
        .from_path(&report)
        .map_err(|error| ReportError::Csv(error.to_string()))?;
    let mut rows = reader
        .deserialize::<CsvReviewRow>()
        .map(|record| {
            record
                .map(ReviewRow::from)
                .map_err(|error| ReportError::Csv(error.to_string()))
        })
        .collect::<Result<Vec<_>, _>>()?;
    if let Some(status) = filter.status {
        rows.retain(|row| row.status.trim().eq_ignore_ascii_case(&status));
    }
    rows.sort_by(|left, right| {
        review_sort_key(left, request.sort_by).cmp(&review_sort_key(right, request.sort_by))
    });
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
        total,
        page: request.page,
        page_size,
        total_pages,
        report_artifact_id: None,
    })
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
}

pub fn import_translation_memory(
    translation_memory_dir: &Path,
    source: &Path,
) -> Result<ImportTranslationMemoryResult, ReportError> {
    if !source.is_file() {
        return Err(ReportError::InvalidTranslationMemorySource);
    }
    let source_bytes =
        fs::read(source).map_err(|error| ReportError::TranslationMemoryIo(error.to_string()))?;
    let destination = translation_memory_dir.join("global.jsonl");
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
        fs::create_dir_all(translation_memory_dir)
            .map_err(|error| ReportError::TranslationMemoryIo(error.to_string()))?;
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
    Ok(ImportTranslationMemoryResult {
        imported,
        duplicates,
        invalid,
        destination,
    })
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

fn resolve_project(projects_dir: &Path, project_id: &str) -> Result<PathBuf, ReportError> {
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

fn opaque_id(prefix: &str) -> String {
    let nonce = ARTIFACT_NONCE.fetch_add(1, Ordering::Relaxed);
    let digest = sha2::Sha256::digest(
        format!("{prefix}:{nonce}:{:?}", std::time::SystemTime::now()).as_bytes(),
    );
    format!("{prefix}-{:x}", digest)
}

fn file_sha256(path: &Path) -> Result<String, ReportError> {
    let bytes = fs::read(path).map_err(|_| ReportError::ArtifactChanged)?;
    let digest = sha2::Sha256::digest(bytes);
    Ok(digest.iter().map(|byte| format!("{byte:02x}")).collect())
}

fn review_sort_key(row: &ReviewRow, sort: ReviewSort) -> String {
    match sort {
        ReviewSort::ItemId => row.item_id.clone(),
        ReviewSort::Status => row.status.clone(),
        ReviewSort::File => row.file.clone(),
        ReviewSort::Line => row.line.clone(),
    }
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
            let parent = self.0.parent().map(Path::to_path_buf);
            let _ = fs::remove_dir_all(&self.0);
            if let Some(parent) = parent {
                let _ = fs::remove_dir(parent);
            }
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
            "\u{feff}item_id,status,file,line,source,translated,notes\n2,llm,b.txt,2,ola,hello,\n1,tm_hit,a.txt,1,mundo,world,\n3,tm_hit,c.txt,3,tchau,bye,\n",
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
        assert_eq!(
            page.rows
                .iter()
                .map(|row| row.item_id.as_str())
                .collect::<Vec<_>>(),
            vec!["1", "3"]
        );
        let _ = fs::remove_dir_all(root);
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
        let _ = fs::remove_dir_all(root);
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
        let _ = fs::remove_dir_all(root);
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
        let _ = fs::remove_dir_all(root);
    }

    #[test]
    fn changed_translated_artifact_invalidates_the_prepared_apply_confirmation() {
        let root = workspace("apply-artifact-change");
        let _cleanup = Cleanup(root.clone());
        let projects = root.join("projects");
        let translated = projects.join("game-1").join("translated");
        let game = root.join("game");
        fs::create_dir_all(&translated).expect("create translated directory");
        fs::create_dir_all(&game).expect("create game directory");
        let translated_file = translated.join("data.txt");
        fs::write(&translated_file, "first translation").expect("write translated file");
        let mut state = ReportState::default();
        let summary = state
            .prepare_apply(
                &projects,
                ApplyRequest {
                    translated_dir: translated,
                    game_root: game,
                },
            )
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
}
