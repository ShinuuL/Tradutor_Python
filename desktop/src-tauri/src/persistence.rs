use crate::contracts::{
    derive_persisted_artifact_id, HistoryPageRequest, JobEvent, JobHistoryPage, JobOutcome,
    LogLevel, Operation, PersistedJob, PersistenceHydration, PersistenceSnapshot,
    RecentProjectReference, RegisteredArtifactReference, SafePreferences,
};
use crate::jobs::supervisor::JobEventSink;
use crate::paths::AppPaths;
use std::collections::HashSet;
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Component, Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{SystemTime, UNIX_EPOCH};
use thiserror::Error;

const SCHEMA_VERSION: u32 = 1;
const MAX_HISTORY_PAGE_SIZE: u32 = 100;
const MAX_ENGINE_URL_LENGTH: usize = 2_048;
const MAX_PERSISTED_ID_LENGTH: usize = 128;
const MAX_JOB_ARTIFACT_LINKS: usize = 1_024;
static TEMP_FILE_COUNTER: AtomicU64 = AtomicU64::new(0);

#[derive(Debug, Error)]
pub enum PersistenceError {
    #[error("could not access persisted state: {0}")]
    Io(#[from] std::io::Error),
    #[error("persisted state is invalid: {0}")]
    InvalidSnapshot(String),
    #[error("safe preferences are invalid")]
    InvalidPreferences,
    #[error("project reference is outside the managed project directory")]
    InvalidProjectReference,
    #[error("artifact reference is invalid or no longer matches its file")]
    InvalidArtifactReference,
    #[error("job record is invalid")]
    InvalidJob,
    #[error("history pageSize must be between 1 and 100")]
    InvalidHistoryPage,
    #[error("persisted state is unavailable")]
    Unavailable,
}

#[derive(Debug)]
pub struct PersistenceStore {
    paths: AppPaths,
    snapshot_path: PathBuf,
}

pub struct PersistingJobEventSink<S> {
    store: Arc<Mutex<PersistenceStore>>,
    project_root: Option<PathBuf>,
    downstream: S,
    active: Mutex<Option<ActivePersistentJob>>,
}

struct ActivePersistentJob {
    job_id: String,
    operation: Operation,
    artifact_ids: Vec<String>,
}

impl<S> PersistingJobEventSink<S> {
    pub fn new(store: Arc<Mutex<PersistenceStore>>, downstream: S) -> Self {
        Self {
            store,
            project_root: None,
            downstream,
            active: Mutex::new(None),
        }
    }

    pub fn new_for_project(
        store: Arc<Mutex<PersistenceStore>>,
        project_root: &Path,
        downstream: S,
    ) -> Result<Self, PersistenceError> {
        let project_root = project_root
            .canonicalize()
            .map_err(|_| PersistenceError::InvalidProjectReference)?;
        if !project_root.is_dir() {
            return Err(PersistenceError::InvalidProjectReference);
        }
        Ok(Self {
            store,
            project_root: Some(project_root),
            downstream,
            active: Mutex::new(None),
        })
    }

    fn observe(&self, event: &JobEvent) -> Result<(), PersistenceError> {
        match event {
            JobEvent::Started { job_id, operation } => {
                let mut active = self
                    .active
                    .lock()
                    .map_err(|_| PersistenceError::Unavailable)?;
                *active = Some(ActivePersistentJob {
                    job_id: job_id.clone(),
                    operation: *operation,
                    artifact_ids: Vec::new(),
                });
                self.store
                    .lock()
                    .map_err(|_| PersistenceError::Unavailable)?
                    .record_job(persisted_open_job(job_id, *operation, Vec::new()))?;
            }
            JobEvent::Artifact { job_id, kind, path } => {
                let artifact_id = self
                    .store
                    .lock()
                    .map_err(|_| PersistenceError::Unavailable)?
                    .register_validated_artifact_in_scope(
                        self.project_root.as_deref(),
                        kind,
                        path,
                    )?;
                let mut active = self
                    .active
                    .lock()
                    .map_err(|_| PersistenceError::Unavailable)?;
                if let Some(active) = active.as_mut().filter(|active| active.job_id == *job_id) {
                    active.artifact_ids.push(artifact_id);
                    deduplicate(&mut active.artifact_ids, |value| value.clone());
                    let artifact_ids = active.artifact_ids.clone();
                    let operation = active.operation;
                    self.store
                        .lock()
                        .map_err(|_| PersistenceError::Unavailable)?
                        .record_job(persisted_open_job(job_id, operation, artifact_ids))?;
                }
            }
            JobEvent::Finished {
                job_id,
                outcome,
                exit_code,
            } => {
                let active = self
                    .active
                    .lock()
                    .map_err(|_| PersistenceError::Unavailable)
                    .map(|mut active| {
                        active
                            .as_ref()
                            .is_some_and(|active| active.job_id == *job_id)
                            .then(|| active.take())
                            .flatten()
                    })?;
                if let Some(active) = active {
                    let recorded_at_unix_ms = SystemTime::now()
                        .duration_since(UNIX_EPOCH)
                        .unwrap_or_default()
                        .as_millis()
                        .try_into()
                        .unwrap_or(u64::MAX);
                    self.store
                        .lock()
                        .map_err(|_| PersistenceError::Unavailable)?
                        .record_job(PersistedJob {
                            job_id: active.job_id,
                            operation: active.operation,
                            outcome: Some(*outcome),
                            exit_code: Some(*exit_code),
                            interrupted: false,
                            recorded_at_unix_ms,
                            artifact_ids: active.artifact_ids,
                        })?;
                }
            }
            _ => {}
        }
        Ok(())
    }
}

impl<S: JobEventSink> JobEventSink for PersistingJobEventSink<S> {
    fn send(&self, event: JobEvent) {
        if self.observe(&event).is_err() {
            self.downstream.send(JobEvent::Log {
                job_id: event.job_id().to_owned(),
                message: "O estado persistido não pôde ser atualizado; o job continuará sem histórico garantido."
                    .into(),
                level: LogLevel::Warning,
            });
        }
        self.downstream.send(event);
    }
}

impl PersistenceStore {
    pub fn new(paths: AppPaths) -> Self {
        let snapshot_path = paths.state_dir.join("snapshot-v1.json");
        Self {
            paths,
            snapshot_path,
        }
    }

    pub fn snapshot_path(&self) -> &Path {
        &self.snapshot_path
    }

    pub fn load(&self) -> Result<PersistenceHydration, PersistenceError> {
        Ok(hydration_from(&self.load_snapshot()?))
    }

    pub fn recover_on_startup(&self) -> Result<(), PersistenceError> {
        if !self.snapshot_path.exists() {
            return Ok(());
        }
        match self.load_snapshot() {
            Ok(recovered) => self.write_snapshot(&recovered),
            Err(PersistenceError::InvalidSnapshot(_)) => {
                self.quarantine_invalid_snapshot()?;
                self.write_snapshot(&empty_snapshot())
            }
            Err(error) => Err(error),
        }
    }

    pub fn save_preferences(
        &self,
        mut preferences: SafePreferences,
    ) -> Result<PersistenceHydration, PersistenceError> {
        validate_preferences(&preferences)?;
        preferences.last_report_directory = preferences
            .last_report_directory
            .as_deref()
            .and_then(|path| self.valid_managed_directory(path));
        let mut snapshot = self.read_snapshot(false)?;
        snapshot.preferences = preferences;
        self.write_snapshot(&snapshot)?;
        Ok(hydration_from(&snapshot))
    }

    pub fn register_recent_project(
        &self,
        mut project: RecentProjectReference,
    ) -> Result<PersistenceHydration, PersistenceError> {
        project = self
            .validate_project_reference(&project)
            .ok_or(PersistenceError::InvalidProjectReference)?;
        let mut snapshot = self.read_snapshot(false)?;
        snapshot
            .recent_projects
            .retain(|existing| existing.project_id != project.project_id);
        snapshot.recent_projects.insert(0, project);
        self.write_snapshot(&snapshot)?;
        Ok(hydration_from(&snapshot))
    }

    pub fn register_artifact(
        &self,
        mut artifact: RegisteredArtifactReference,
    ) -> Result<(), PersistenceError> {
        artifact = self
            .validate_artifact_reference(&artifact)
            .ok_or(PersistenceError::InvalidArtifactReference)?;
        let mut snapshot = self.read_snapshot(false)?;
        snapshot
            .registered_artifacts
            .retain(|existing| existing.artifact_id != artifact.artifact_id);
        snapshot.registered_artifacts.push(artifact);
        self.write_snapshot(&snapshot)?;
        Ok(())
    }

    pub fn register_validated_artifact(
        &self,
        kind: &str,
        path: &Path,
    ) -> Result<String, PersistenceError> {
        self.register_validated_artifact_in_scope(None, kind, path)
    }

    fn register_validated_artifact_in_scope(
        &self,
        expected_project_root: Option<&Path>,
        kind: &str,
        path: &Path,
    ) -> Result<String, PersistenceError> {
        let managed_root = self
            .paths
            .projects_dir
            .canonicalize()
            .map_err(|_| PersistenceError::InvalidArtifactReference)?;
        let path = path
            .canonicalize()
            .map_err(|_| PersistenceError::InvalidArtifactReference)?;
        if kind.trim().is_empty() || !path.is_file() || !path.starts_with(&managed_root) {
            return Err(PersistenceError::InvalidArtifactReference);
        }
        let relative = path
            .strip_prefix(&managed_root)
            .map_err(|_| PersistenceError::InvalidArtifactReference)?;
        let project_component = relative
            .components()
            .next()
            .filter(|component| matches!(component, Component::Normal(_)))
            .ok_or(PersistenceError::InvalidArtifactReference)?;
        let project_id = project_component.as_os_str().to_string_lossy().into_owned();
        let project_directory = managed_root
            .join(project_component.as_os_str())
            .canonicalize()
            .map_err(|_| PersistenceError::InvalidProjectReference)?;
        if expected_project_root.is_some_and(|expected| project_directory != expected) {
            return Err(PersistenceError::InvalidArtifactReference);
        }
        let project = self
            .validate_project_reference(&RecentProjectReference {
                project_id: project_id.clone(),
                project_directory,
            })
            .ok_or(PersistenceError::InvalidProjectReference)?;

        let mut artifact =
            RegisteredArtifactReference::from_file("artifact-pending", &project_id, kind, &path)?;
        artifact.artifact_id = derive_persisted_artifact_id(
            &self.paths.projects_dir,
            &project_id,
            kind,
            &path,
            &artifact.sha256,
        )
        .ok_or(PersistenceError::InvalidArtifactReference)?;
        artifact = self
            .validate_artifact_reference(&artifact)
            .ok_or(PersistenceError::InvalidArtifactReference)?;

        let artifact_id = artifact.artifact_id.clone();
        let mut snapshot = self.read_snapshot(false)?;
        snapshot
            .recent_projects
            .retain(|existing| existing.project_id != project.project_id);
        snapshot.recent_projects.insert(0, project);
        snapshot
            .registered_artifacts
            .retain(|existing| existing.artifact_id != artifact_id);
        snapshot.registered_artifacts.push(artifact);
        self.write_snapshot(&snapshot)?;
        Ok(artifact_id)
    }

    pub fn record_job(&self, mut job: PersistedJob) -> Result<(), PersistenceError> {
        if !valid_persisted_job(&job) {
            return Err(PersistenceError::InvalidJob);
        }
        let mut snapshot = self.read_snapshot(false)?;
        let valid_artifacts = snapshot
            .registered_artifacts
            .iter()
            .map(|artifact| artifact.artifact_id.as_str())
            .collect::<HashSet<_>>();
        job.artifact_ids
            .retain(|artifact_id| valid_artifacts.contains(artifact_id.as_str()));
        deduplicate(&mut job.artifact_ids, |value| value.clone());
        snapshot
            .jobs
            .retain(|existing| existing.job_id != job.job_id);
        snapshot.jobs.push(job);
        self.write_snapshot(&snapshot)?;
        Ok(())
    }

    pub fn job_history(
        &self,
        request: HistoryPageRequest,
    ) -> Result<JobHistoryPage, PersistenceError> {
        if !(1..=MAX_HISTORY_PAGE_SIZE).contains(&request.page_size) {
            return Err(PersistenceError::InvalidHistoryPage);
        }
        let mut jobs = self.load_snapshot()?.jobs;
        jobs.retain(|job| job.outcome.is_some());
        jobs.sort_by(|left, right| {
            right
                .recorded_at_unix_ms
                .cmp(&left.recorded_at_unix_ms)
                .then_with(|| right.job_id.cmp(&left.job_id))
        });
        let total = jobs.len() as u64;
        let total_pages = total.div_ceil(u64::from(request.page_size)) as u32;
        let start = usize::try_from(request.page)
            .unwrap_or(usize::MAX)
            .saturating_mul(request.page_size as usize);
        let entries = jobs
            .into_iter()
            .skip(start)
            .take(request.page_size as usize)
            .collect();
        Ok(JobHistoryPage {
            entries,
            total,
            page: request.page,
            page_size: request.page_size,
            total_pages,
        })
    }

    fn read_snapshot(
        &self,
        recover_interrupted: bool,
    ) -> Result<PersistenceSnapshot, PersistenceError> {
        let bytes = match fs::read(&self.snapshot_path) {
            Ok(bytes) => bytes,
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
                return Ok(empty_snapshot())
            }
            Err(error) => return Err(error.into()),
        };
        let mut snapshot = serde_json::from_slice::<PersistenceSnapshot>(&bytes)
            .map_err(|error| PersistenceError::InvalidSnapshot(error.to_string()))?;
        if snapshot.schema_version != SCHEMA_VERSION {
            return Err(PersistenceError::InvalidSnapshot(format!(
                "unsupported schema version {}",
                snapshot.schema_version
            )));
        }
        self.sanitize_snapshot(&mut snapshot, recover_interrupted);
        Ok(snapshot)
    }

    pub(crate) fn load_snapshot(&self) -> Result<PersistenceSnapshot, PersistenceError> {
        self.read_snapshot(true)
    }

    fn sanitize_snapshot(&self, snapshot: &mut PersistenceSnapshot, recover_interrupted: bool) {
        if validate_preferences(&snapshot.preferences).is_err() {
            snapshot.preferences = SafePreferences::default();
        }
        snapshot.preferences.last_report_directory = snapshot
            .preferences
            .last_report_directory
            .as_deref()
            .and_then(|path| self.valid_managed_directory(path));

        snapshot.recent_projects = snapshot
            .recent_projects
            .iter()
            .filter_map(|project| self.validate_project_reference(project))
            .collect();
        deduplicate(&mut snapshot.recent_projects, |project| {
            project.project_id.clone()
        });

        snapshot.registered_artifacts = snapshot
            .registered_artifacts
            .iter()
            .filter_map(|artifact| self.validate_artifact_reference(artifact))
            .collect();
        deduplicate(&mut snapshot.registered_artifacts, |artifact| {
            artifact.artifact_id.clone()
        });

        let valid_artifacts = snapshot
            .registered_artifacts
            .iter()
            .map(|artifact| artifact.artifact_id.as_str())
            .collect::<HashSet<_>>();
        snapshot.jobs.retain(valid_persisted_job);
        for job in &mut snapshot.jobs {
            job.artifact_ids
                .retain(|artifact_id| valid_artifacts.contains(artifact_id.as_str()));
            deduplicate(&mut job.artifact_ids, |value| value.clone());
            if recover_interrupted && job.outcome.is_none() {
                job.outcome = Some(JobOutcome::Cancelled);
                job.exit_code = None;
                job.interrupted = true;
            }
        }
        deduplicate(&mut snapshot.jobs, |job| job.job_id.clone());
    }

    fn validate_project_reference(
        &self,
        project: &RecentProjectReference,
    ) -> Option<RecentProjectReference> {
        let component = Path::new(&project.project_id);
        if project.project_id.trim().is_empty()
            || component.components().count() != 1
            || !matches!(component.components().next(), Some(Component::Normal(_)))
        {
            return None;
        }
        let managed_root = self.paths.projects_dir.canonicalize().ok()?;
        let expected = managed_root.join(component).canonicalize().ok()?;
        let provided = project.project_directory.canonicalize().ok()?;
        if !provided.is_dir() || provided != expected || !provided.starts_with(&managed_root) {
            return None;
        }
        Some(RecentProjectReference {
            project_id: project.project_id.clone(),
            project_directory: provided,
        })
    }

    fn validate_artifact_reference(
        &self,
        artifact: &RegisteredArtifactReference,
    ) -> Option<RegisteredArtifactReference> {
        if artifact.artifact_id.trim().is_empty()
            || !is_safe_persisted_id(&artifact.artifact_id)
            || artifact.kind.trim().is_empty()
            || artifact.sha256.len() != 64
        {
            return None;
        }
        let project = self.validate_project_reference(&RecentProjectReference {
            project_id: artifact.project_id.clone(),
            project_directory: self.paths.projects_dir.join(&artifact.project_id),
        })?;
        let path = artifact.path.canonicalize().ok()?;
        if !path.is_file() || !path.starts_with(&project.project_directory) {
            return None;
        }
        let actual = RegisteredArtifactReference::from_file(
            &artifact.artifact_id,
            &artifact.project_id,
            &artifact.kind,
            &path,
        )
        .ok()?;
        let expected_id = derive_persisted_artifact_id(
            &self.paths.projects_dir,
            &artifact.project_id,
            &artifact.kind,
            &path,
            &actual.sha256,
        )?;
        (actual.sha256 == artifact.sha256 && artifact.artifact_id == expected_id).then_some(
            RegisteredArtifactReference {
                artifact_id: expected_id,
                project_id: artifact.project_id.clone(),
                kind: artifact.kind.clone(),
                path,
                sha256: actual.sha256,
            },
        )
    }

    fn valid_managed_directory(&self, path: &Path) -> Option<PathBuf> {
        let managed_root = self.paths.projects_dir.canonicalize().ok()?;
        let path = path.canonicalize().ok()?;
        (path.is_dir() && path.starts_with(managed_root)).then_some(path)
    }

    fn write_snapshot(&self, snapshot: &PersistenceSnapshot) -> Result<(), PersistenceError> {
        fs::create_dir_all(&self.paths.state_dir)?;
        let sequence = TEMP_FILE_COUNTER.fetch_add(1, Ordering::Relaxed);
        let temp_path = self.paths.state_dir.join(format!(
            ".snapshot-v1.json.{}.{}.tmp",
            std::process::id(),
            sequence
        ));
        let result = (|| {
            let mut file = OpenOptions::new()
                .create_new(true)
                .write(true)
                .open(&temp_path)?;
            serde_json::to_writer_pretty(&mut file, snapshot)
                .map_err(|error| PersistenceError::InvalidSnapshot(error.to_string()))?;
            file.write_all(b"\n")?;
            file.sync_all()?;
            fs::rename(&temp_path, &self.snapshot_path)?;
            Ok(())
        })();
        if result.is_err() {
            let _ = fs::remove_file(&temp_path);
        }
        result
    }

    fn quarantine_invalid_snapshot(&self) -> Result<PathBuf, PersistenceError> {
        for _ in 0..128 {
            let sequence = TEMP_FILE_COUNTER.fetch_add(1, Ordering::Relaxed);
            let quarantine = self.paths.state_dir.join(format!(
                "snapshot-v1.invalid-{}-{sequence}.json",
                std::process::id()
            ));
            if quarantine.exists() {
                continue;
            }
            fs::rename(&self.snapshot_path, &quarantine)?;
            return Ok(quarantine);
        }
        Err(std::io::Error::new(
            std::io::ErrorKind::AlreadyExists,
            "could not allocate a unique invalid snapshot quarantine path",
        )
        .into())
    }
}

fn empty_snapshot() -> PersistenceSnapshot {
    PersistenceSnapshot {
        schema_version: SCHEMA_VERSION,
        preferences: SafePreferences::default(),
        recent_projects: Vec::new(),
        registered_artifacts: Vec::new(),
        jobs: Vec::new(),
    }
}

fn hydration_from(snapshot: &PersistenceSnapshot) -> PersistenceHydration {
    PersistenceHydration {
        schema_version: snapshot.schema_version,
        preferences: snapshot.preferences.clone(),
        recent_projects: snapshot.recent_projects.clone(),
    }
}

fn persisted_open_job(
    job_id: &str,
    operation: Operation,
    artifact_ids: Vec<String>,
) -> PersistedJob {
    PersistedJob {
        job_id: job_id.to_owned(),
        operation,
        outcome: None,
        exit_code: None,
        interrupted: false,
        recorded_at_unix_ms: SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_millis()
            .try_into()
            .unwrap_or(u64::MAX),
        artifact_ids,
    }
}

fn validate_preferences(preferences: &SafePreferences) -> Result<(), PersistenceError> {
    let safe_text = |value: &str, max_len: usize| {
        value.len() <= max_len && !value.chars().any(char::is_control)
    };
    if !is_safe_engine_url(&preferences.engine_url)
        || !safe_text(&preferences.engine_model, 256)
        || preferences.scan_preset.trim().is_empty()
        || !safe_text(&preferences.scan_preset, 64)
        || !(1..=4096).contains(&preferences.max_file_mb)
        || !(1..=10_000).contains(&preferences.scan_context)
        || !(1..=10_000).contains(&preferences.scan_batch_size)
        || !(1..=50).contains(&preferences.chunk_size)
        || !(0.0..=1.0).contains(&preferences.low_cost_threshold)
    {
        return Err(PersistenceError::InvalidPreferences);
    }
    Ok(())
}

fn is_safe_engine_url(value: &str) -> bool {
    if value.is_empty()
        || value.len() > MAX_ENGINE_URL_LENGTH
        || value.trim() != value
        || value.contains('@')
    {
        return false;
    }
    let Ok(url) = tauri::Url::parse(value) else {
        return false;
    };
    url.scheme() == "http"
        && matches!(url.host_str(), Some("localhost" | "127.0.0.1" | "[::1]"))
        && url.username().is_empty()
        && url.password().is_none()
        && url.port() != Some(0)
        && url.query().is_none()
        && url.fragment().is_none()
}

fn valid_persisted_job(job: &PersistedJob) -> bool {
    if !is_safe_persisted_id(&job.job_id)
        || job.artifact_ids.len() > MAX_JOB_ARTIFACT_LINKS
        || job
            .artifact_ids
            .iter()
            .any(|artifact_id| !is_safe_persisted_id(artifact_id))
    {
        return false;
    }
    matches!(
        (job.outcome, job.exit_code, job.interrupted),
        (None, None, false) | (Some(JobOutcome::Cancelled), None, true) | (Some(_), Some(_), false)
    )
}

fn is_safe_persisted_id(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= MAX_PERSISTED_ID_LENGTH
        && value
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'_'))
}

fn deduplicate<T, K>(values: &mut Vec<T>, key: impl Fn(&T) -> K)
where
    K: Eq + std::hash::Hash,
{
    let mut seen = HashSet::new();
    values.retain(|value| seen.insert(key(value)));
}

#[tauri::command]
pub fn load_persisted_state(
    store: tauri::State<'_, Arc<Mutex<PersistenceStore>>>,
) -> Result<PersistenceHydration, String> {
    store
        .lock()
        .map_err(|_| PersistenceError::Unavailable.to_string())?
        .load()
        .map_err(|error| error.to_string())
}

#[tauri::command]
pub fn save_preferences(
    store: tauri::State<'_, Arc<Mutex<PersistenceStore>>>,
    preferences: SafePreferences,
) -> Result<PersistenceHydration, String> {
    store
        .lock()
        .map_err(|_| PersistenceError::Unavailable.to_string())?
        .save_preferences(preferences)
        .map_err(|error| error.to_string())
}

#[tauri::command]
pub fn register_recent_project(
    store: tauri::State<'_, Arc<Mutex<PersistenceStore>>>,
    project: RecentProjectReference,
) -> Result<PersistenceHydration, String> {
    store
        .lock()
        .map_err(|_| PersistenceError::Unavailable.to_string())?
        .register_recent_project(project)
        .map_err(|error| error.to_string())
}

#[tauri::command]
pub fn load_job_history(
    store: tauri::State<'_, Arc<Mutex<PersistenceStore>>>,
    request: HistoryPageRequest,
) -> Result<JobHistoryPage, String> {
    store
        .lock()
        .map_err(|_| PersistenceError::Unavailable.to_string())?
        .job_history(request)
        .map_err(|error| error.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::contracts::{
        HistoryPageRequest, JobOutcome, Operation, PersistedJob, RecentProjectReference,
        SafePreferences, TranslationModePreference,
    };
    use crate::paths::AppPaths;
    use serde_json::json;
    use std::fs;
    use std::path::PathBuf;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::sync::{mpsc, Arc};

    static FIXTURE_COUNTER: AtomicUsize = AtomicUsize::new(0);

    #[test]
    fn validated_events_persist_in_flight_job_and_artifacts_before_terminal_event() {
        let fixture = Fixture::new("event-integration");
        let project = fixture.project("game-1");
        let artifact = project.join("reports").join("translation_report.csv");
        fs::create_dir_all(artifact.parent().expect("artifact parent"))
            .expect("create artifact directory");
        fs::write(&artifact, "item_id,status\nT1,llm\n").expect("write artifact");
        let store = Arc::new(Mutex::new(PersistenceStore::new(fixture.paths.clone())));
        let (downstream, _events) = mpsc::channel();
        let sink = PersistingJobEventSink::new(store.clone(), downstream);

        sink.send(crate::contracts::JobEvent::Started {
            job_id: "job-7".into(),
            operation: Operation::Translate,
        });
        let started = store
            .lock()
            .expect("store lock")
            .read_snapshot(false)
            .expect("load raw state after start");
        assert_eq!(started.jobs.len(), 1);
        assert_eq!(started.jobs[0].job_id, "job-7");
        assert_eq!(started.jobs[0].outcome, None);

        sink.send(crate::contracts::JobEvent::Artifact {
            job_id: "job-7".into(),
            kind: "translationCsv".into(),
            path: artifact.clone(),
        });
        let artifact_boundary = store
            .lock()
            .expect("store lock")
            .read_snapshot(false)
            .expect("load raw state after artifact");
        assert_eq!(artifact_boundary.jobs[0].artifact_ids.len(), 1);
        sink.send(crate::contracts::JobEvent::Finished {
            job_id: "job-7".into(),
            outcome: JobOutcome::Succeeded,
            exit_code: 0,
        });

        let snapshot = store
            .lock()
            .expect("store lock")
            .load_snapshot()
            .expect("load terminal snapshot");
        assert_eq!(snapshot.recent_projects.len(), 1);
        assert_eq!(snapshot.recent_projects[0].project_id, "game-1");
        assert_eq!(snapshot.registered_artifacts.len(), 1);
        assert_eq!(snapshot.registered_artifacts[0].kind, "translationCsv");
        assert_eq!(snapshot.jobs.len(), 1);
        assert_eq!(snapshot.jobs[0].job_id, "job-7");
        assert_eq!(snapshot.jobs[0].outcome, Some(JobOutcome::Succeeded));
        assert_eq!(snapshot.jobs[0].artifact_ids.len(), 1);

        fs::write(&artifact, "item_id,status\nT1,changed\n").expect("tamper artifact");
        let reopened = PersistenceStore::new(fixture.paths.clone())
            .load_snapshot()
            .expect("reopen sanitized snapshot");
        assert!(reopened.registered_artifacts.is_empty());
        assert!(reopened.jobs[0].artifact_ids.is_empty());
    }

    #[test]
    fn crash_after_started_event_recovers_job_as_cancelled_in_history() {
        let fixture = Fixture::new("event-crash-after-start");
        let store = Arc::new(Mutex::new(PersistenceStore::new(fixture.paths.clone())));
        let (downstream, _events) = mpsc::channel();
        let sink = PersistingJobEventSink::new(store, downstream);

        sink.send(crate::contracts::JobEvent::Started {
            job_id: "job-crashed-after-start".into(),
            operation: Operation::Apply,
        });
        drop(sink);

        let reopened = PersistenceStore::new(fixture.paths.clone());
        reopened.recover_on_startup().expect("recover after crash");
        let history = reopened
            .job_history(HistoryPageRequest {
                page: 0,
                page_size: 25,
            })
            .expect("load recovered history");

        assert_eq!(history.total, 1);
        assert_eq!(history.entries[0].job_id, "job-crashed-after-start");
        assert_eq!(history.entries[0].outcome, Some(JobOutcome::Cancelled));
        assert!(history.entries[0].interrupted);
        assert_eq!(history.entries[0].exit_code, None);
    }

    #[test]
    fn unvalidated_artifact_event_is_not_registered() {
        let fixture = Fixture::new("event-outside-project");
        let outside = fixture.root.join("outside.csv");
        fs::write(&outside, "item_id,status\nT1,llm\n").expect("write outside artifact");
        let store = Arc::new(Mutex::new(PersistenceStore::new(fixture.paths.clone())));
        let (downstream, events) = mpsc::channel();
        let sink = PersistingJobEventSink::new(store.clone(), downstream);

        sink.send(crate::contracts::JobEvent::Started {
            job_id: "job-8".into(),
            operation: Operation::Translate,
        });
        sink.send(crate::contracts::JobEvent::Artifact {
            job_id: "job-8".into(),
            kind: "translationCsv".into(),
            path: outside,
        });
        let emitted = [
            events
                .recv_timeout(std::time::Duration::from_secs(1))
                .expect("started event"),
            events
                .recv_timeout(std::time::Duration::from_secs(1))
                .expect("recoverable persistence warning"),
            events
                .recv_timeout(std::time::Duration::from_secs(1))
                .expect("original artifact event"),
        ];
        assert!(matches!(
            &emitted[1],
            crate::contracts::JobEvent::Log {
                job_id,
                level: crate::contracts::LogLevel::Warning,
                message,
            } if job_id == "job-8" && message.contains("persist")
        ));
        assert!(matches!(
            &emitted[2],
            crate::contracts::JobEvent::Artifact { job_id, .. } if job_id == "job-8"
        ));
        sink.send(crate::contracts::JobEvent::Finished {
            job_id: "job-8".into(),
            outcome: JobOutcome::Failed,
            exit_code: 1,
        });

        let snapshot = store
            .lock()
            .expect("store lock")
            .load_snapshot()
            .expect("load terminal snapshot");
        assert!(snapshot.recent_projects.is_empty());
        assert!(snapshot.registered_artifacts.is_empty());
        assert!(snapshot.jobs[0].artifact_ids.is_empty());
    }

    #[test]
    fn scoped_sink_rejects_an_artifact_from_another_managed_project() {
        let fixture = Fixture::new("event-other-project");
        let expected_project = fixture.project("game-1");
        let other_project = fixture.project("game-2");
        let artifact = other_project.join("reports").join("translation.csv");
        fs::create_dir_all(&expected_project).expect("create expected project");
        fs::create_dir_all(artifact.parent().expect("artifact parent"))
            .expect("create artifact parent");
        fs::write(&artifact, "item_id,status\nT1,llm\n").expect("write artifact");
        let store = Arc::new(Mutex::new(PersistenceStore::new(fixture.paths.clone())));
        let (downstream, events) = mpsc::channel();
        let sink =
            PersistingJobEventSink::new_for_project(store.clone(), &expected_project, downstream)
                .expect("scoped sink");

        sink.send(crate::contracts::JobEvent::Started {
            job_id: "job-9".into(),
            operation: Operation::Translate,
        });
        sink.send(crate::contracts::JobEvent::Artifact {
            job_id: "job-9".into(),
            kind: "translationCsv".into(),
            path: artifact,
        });
        let emitted = [
            events.recv().expect("started"),
            events.recv().expect("warning"),
            events.recv().expect("original artifact"),
        ];
        assert!(matches!(
            &emitted[1],
            crate::contracts::JobEvent::Log {
                level: LogLevel::Warning,
                ..
            }
        ));
        assert!(store
            .lock()
            .expect("store")
            .load_snapshot()
            .expect("snapshot")
            .registered_artifacts
            .is_empty());
    }

    #[test]
    fn poisoned_persistence_lock_emits_a_recoverable_warning_and_original_event() {
        let fixture = Fixture::new("event-poisoned-store");
        let project = fixture.project("game-1");
        let artifact = project.join("reports").join("translation.csv");
        fs::create_dir_all(artifact.parent().expect("artifact parent"))
            .expect("create artifact parent");
        fs::write(&artifact, "item_id,status\nT1,llm\n").expect("write artifact");
        let store = Arc::new(Mutex::new(PersistenceStore::new(fixture.paths.clone())));
        let poisoned = store.clone();
        let _ = std::thread::spawn(move || {
            let _guard = poisoned.lock().expect("initial lock");
            panic!("poison persistence lock");
        })
        .join();
        let (downstream, events) = mpsc::channel();
        let sink = PersistingJobEventSink::new(store, downstream);

        sink.send(crate::contracts::JobEvent::Artifact {
            job_id: "job-lock".into(),
            kind: "translationCsv".into(),
            path: artifact,
        });

        assert_warning_then_original_artifact(&events, "job-lock");
    }

    #[test]
    fn persistence_io_failure_emits_a_recoverable_warning_and_original_event() {
        let fixture = Fixture::new("event-io-failure");
        let project = fixture.project("game-1");
        let artifact = project.join("reports").join("translation.csv");
        fs::create_dir_all(artifact.parent().expect("artifact parent"))
            .expect("create artifact parent");
        fs::write(&artifact, "item_id,status\nT1,llm\n").expect("write artifact");
        let blocked_parent = fixture.root.join("blocked-state-parent");
        fs::write(&blocked_parent, "not a directory").expect("write blocking file");
        let mut failing_store = PersistenceStore::new(fixture.paths.clone());
        failing_store.snapshot_path = blocked_parent.join("snapshot-v1.json");
        let store = Arc::new(Mutex::new(failing_store));
        let (downstream, events) = mpsc::channel();
        let sink = PersistingJobEventSink::new_for_project(store, &project, downstream)
            .expect("scoped sink");

        sink.send(crate::contracts::JobEvent::Artifact {
            job_id: "job-io".into(),
            kind: "translationCsv".into(),
            path: artifact,
        });

        assert_warning_then_original_artifact(&events, "job-io");
    }

    fn assert_warning_then_original_artifact(
        events: &mpsc::Receiver<crate::contracts::JobEvent>,
        expected_job_id: &str,
    ) {
        assert!(matches!(
            events.recv().expect("recoverable warning"),
            crate::contracts::JobEvent::Log {
                job_id,
                level: LogLevel::Warning,
                ..
            } if job_id == expected_job_id
        ));
        assert!(matches!(
            events.recv().expect("original artifact"),
            crate::contracts::JobEvent::Artifact { job_id, .. }
                if job_id == expected_job_id
        ));
    }

    #[test]
    fn round_trips_only_safe_preferences_in_a_versioned_atomic_snapshot() {
        let fixture = Fixture::new("safe-preferences");
        let report_dir = fixture.project("game-1").join("reports");
        fs::create_dir_all(&report_dir).expect("create report directory");
        let store = PersistenceStore::new(fixture.paths.clone());
        let preferences = SafePreferences {
            last_report_directory: Some(report_dir.canonicalize().expect("canonical report dir")),
            engine_url: "http://localhost:11434".into(),
            engine_model: "qwen2.5:7b".into(),
            scan_preset: "completo".into(),
            max_file_mb: 64,
            scan_context: 3,
            scan_batch_size: 16,
            dedupe: true,
            skip_plugin_js: true,
            translation_mode: TranslationModePreference::LowCost,
            chunk_size: 12,
            low_cost_threshold: 0.82,
        };

        store
            .save_preferences(preferences.clone())
            .expect("save safe preferences");
        let loaded = store.load().expect("load snapshot");

        assert_eq!(loaded.schema_version, 1);
        assert_eq!(loaded.preferences, preferences);
        let persisted = fs::read_to_string(store.snapshot_path()).expect("read snapshot");
        assert!(persisted.contains("\"schemaVersion\": 1"));
        assert!(!persisted.contains("confirmationToken"));
        assert!(!persisted.contains("authorizationToken"));
        assert!(!persisted.contains("forceEngine"));
        assert!(!persisted.contains("secret"));
        assert_eq!(
            fs::read_dir(&fixture.paths.state_dir)
                .expect("read state directory")
                .filter_map(Result::ok)
                .filter(|entry| entry.file_name().to_string_lossy().contains(".tmp"))
                .count(),
            0
        );
    }

    #[test]
    fn rejects_unsafe_or_unknown_fields_in_the_disk_schema() {
        let fixture = Fixture::new("unsafe-fields");
        let store = PersistenceStore::new(fixture.paths.clone());
        fs::create_dir_all(&fixture.paths.state_dir).expect("create state directory");
        fs::write(
            store.snapshot_path(),
            serde_json::to_vec_pretty(&json!({
                "schemaVersion": 1,
                "preferences": SafePreferences::default(),
                "recentProjects": [],
                "registeredArtifacts": [],
                "jobs": [],
                "confirmationToken": "must-not-survive",
                "authorizationToken": "must-not-survive",
                "forceEngine": true,
                "secret": "must-not-survive"
            }))
            .expect("serialize tampered snapshot"),
        )
        .expect("write tampered snapshot");

        assert!(matches!(
            store.load(),
            Err(PersistenceError::InvalidSnapshot(_))
        ));
    }

    #[test]
    fn resets_preferences_if_disk_tampering_injects_a_non_local_engine_url() {
        let fixture = Fixture::new("tampered-preferences");
        let store = PersistenceStore::new(fixture.paths.clone());
        store
            .save_preferences(SafePreferences::default())
            .expect("save safe preferences");
        let mut disk: serde_json::Value =
            serde_json::from_slice(&fs::read(store.snapshot_path()).expect("read valid snapshot"))
                .expect("parse valid snapshot");
        disk["preferences"]["engineUrl"] =
            json!("http://user:password@example.invalid/api?token=secret");
        fs::write(
            store.snapshot_path(),
            serde_json::to_vec_pretty(&disk).expect("serialize tampered preferences"),
        )
        .expect("write tampered preferences");

        let loaded = store.load().expect("load sanitized preferences");

        assert_eq!(loaded.preferences, SafePreferences::default());
    }

    #[test]
    fn accepts_only_bounded_parsed_http_loopback_engine_urls() {
        let fixture = Fixture::new("strict-engine-url");
        let store = PersistenceStore::new(fixture.paths.clone());
        for engine_url in [
            "http://localhost:11434",
            "http://127.0.0.1:11434/api",
            "http://[::1]:11434",
        ] {
            let preferences = SafePreferences {
                engine_url: engine_url.into(),
                ..SafePreferences::default()
            };
            store
                .save_preferences(preferences)
                .expect("accept parsed loopback URL");
        }

        let overlong = format!("http://localhost:11434/{}", "a".repeat(2_049));
        for engine_url in [
            "https://localhost:11434",
            "http://example.invalid:11434",
            "http://user:password@localhost:11434",
            "http://localhost:not-a-port",
            "http://localhost:0",
            "http://localhost:70000",
            "http://localhost:11434?token=secret",
            "http://localhost:11434#fragment",
            " http://localhost:11434",
            overlong.as_str(),
        ] {
            let preferences = SafePreferences {
                engine_url: engine_url.into(),
                ..SafePreferences::default()
            };
            assert!(matches!(
                store.save_preferences(preferences),
                Err(PersistenceError::InvalidPreferences)
            ));
        }
    }

    #[test]
    fn omits_tampered_or_missing_project_and_artifact_references_on_load() {
        let fixture = Fixture::new("tampered-references");
        let valid_project = fixture.project("game-1");
        let valid_artifact = valid_project.join("reports").join("scan.jsonl");
        fs::create_dir_all(valid_artifact.parent().expect("artifact parent"))
            .expect("create valid project");
        fs::write(&valid_artifact, "{}\n").expect("write valid artifact");
        let outside = fixture.root.join("outside").join("stolen.jsonl");
        fs::create_dir_all(outside.parent().expect("outside parent")).expect("create outside");
        fs::write(&outside, "{}\n").expect("write outside artifact");
        let store = PersistenceStore::new(fixture.paths.clone());

        store
            .register_recent_project(RecentProjectReference {
                project_id: "game-1".into(),
                project_directory: valid_project.clone(),
            })
            .expect("register valid project");
        store
            .register_validated_artifact("scanJsonl", &valid_artifact)
            .expect("register valid artifact");

        let mut disk: serde_json::Value =
            serde_json::from_slice(&fs::read(store.snapshot_path()).expect("read valid snapshot"))
                .expect("parse snapshot");
        disk["recentProjects"][0]["projectDirectory"] = json!(outside.parent());
        disk["registeredArtifacts"][0]["path"] = json!(outside);
        fs::write(
            store.snapshot_path(),
            serde_json::to_vec_pretty(&disk).expect("serialize tampered snapshot"),
        )
        .expect("write tampered snapshot");

        let loaded = store.load_snapshot().expect("load sanitized snapshot");
        assert!(loaded.recent_projects.is_empty());
        assert!(loaded.registered_artifacts.is_empty());
    }

    #[test]
    fn omits_artifacts_and_job_links_when_disk_tampering_changes_the_artifact_id() {
        let fixture = Fixture::new("tampered-artifact-id");
        let project = fixture.project("game-1");
        let artifact = project.join("reports").join("scan.jsonl");
        fs::create_dir_all(artifact.parent().expect("artifact parent"))
            .expect("create artifact directory");
        fs::write(&artifact, "{}\n").expect("write artifact");
        let store = PersistenceStore::new(fixture.paths.clone());
        let artifact_id = store
            .register_validated_artifact("scanJsonl", &artifact)
            .expect("register artifact");
        store
            .record_job(PersistedJob {
                job_id: "job-1".into(),
                operation: Operation::Scan,
                outcome: Some(JobOutcome::Succeeded),
                exit_code: Some(0),
                interrupted: false,
                recorded_at_unix_ms: 1,
                artifact_ids: vec![artifact_id],
            })
            .expect("record linked job");

        let mut disk: serde_json::Value =
            serde_json::from_slice(&fs::read(store.snapshot_path()).expect("read snapshot"))
                .expect("parse snapshot");
        disk["registeredArtifacts"][0]["artifactId"] = json!("artifact-forged");
        fs::write(
            store.snapshot_path(),
            serde_json::to_vec_pretty(&disk).expect("serialize tampered snapshot"),
        )
        .expect("write tampered snapshot");

        let loaded = store.load_snapshot().expect("load sanitized snapshot");
        assert!(loaded.registered_artifacts.is_empty());
        assert!(loaded.jobs[0].artifact_ids.is_empty());
    }

    #[test]
    fn omits_artifacts_and_job_links_when_disk_tampering_changes_the_kind() {
        let fixture = Fixture::new("tampered-artifact-kind");
        let project = fixture.project("game-1");
        let artifact = project.join("reports").join("translation_report.csv");
        fs::create_dir_all(artifact.parent().expect("artifact parent"))
            .expect("create artifact directory");
        fs::write(&artifact, "item_id,status\nT1,llm\n").expect("write artifact");
        let store = PersistenceStore::new(fixture.paths.clone());
        let artifact_id = store
            .register_validated_artifact("translationCsv", &artifact)
            .expect("register artifact");
        store
            .record_job(PersistedJob {
                job_id: "job-2".into(),
                operation: Operation::Translate,
                outcome: Some(JobOutcome::Succeeded),
                exit_code: Some(0),
                interrupted: false,
                recorded_at_unix_ms: 2,
                artifact_ids: vec![artifact_id],
            })
            .expect("record linked job");

        let mut disk: serde_json::Value =
            serde_json::from_slice(&fs::read(store.snapshot_path()).expect("read snapshot"))
                .expect("parse snapshot");
        disk["registeredArtifacts"][0]["kind"] = json!("restoreManifest");
        fs::write(
            store.snapshot_path(),
            serde_json::to_vec_pretty(&disk).expect("serialize tampered snapshot"),
        )
        .expect("write tampered snapshot");

        let loaded = store.load_snapshot().expect("load sanitized snapshot");
        assert!(loaded.registered_artifacts.is_empty());
        assert!(loaded.jobs[0].artifact_ids.is_empty());
    }

    #[test]
    fn interrupted_jobs_become_cancelled_and_keep_only_revalidated_artifact_links() {
        let fixture = Fixture::new("interrupted-job");
        let project = fixture.project("game-1");
        let reports = project.join("reports");
        fs::create_dir_all(&reports).expect("create reports");
        let kept = reports.join("scan.jsonl");
        let removed = reports.join("translation_report.csv");
        fs::write(&kept, "{}\n").expect("write kept artifact");
        fs::write(&removed, "item_id,status\n").expect("write removed artifact");
        let store = PersistenceStore::new(fixture.paths.clone());
        let kept_id = store
            .register_validated_artifact("scanJsonl", &kept)
            .expect("register kept artifact");
        let removed_id = store
            .register_validated_artifact("translationCsv", &removed)
            .expect("register removed artifact");
        store
            .record_job(PersistedJob {
                job_id: "job-open".into(),
                operation: Operation::Apply,
                outcome: None,
                exit_code: None,
                interrupted: false,
                recorded_at_unix_ms: 42,
                artifact_ids: vec![kept_id.clone(), removed_id],
            })
            .expect("record open job");
        fs::remove_file(removed).expect("remove stale artifact");

        let loaded = store.load_snapshot().expect("recover snapshot");
        let job = loaded.jobs.first().expect("recovered job");
        assert_eq!(job.outcome, Some(JobOutcome::Cancelled));
        assert!(job.interrupted);
        assert_eq!(job.artifact_ids, vec![kept_id]);
        assert_eq!(loaded.registered_artifacts.len(), 1);
    }

    #[test]
    fn rejects_inconsistent_job_states_before_persisting_them() {
        let fixture = Fixture::new("invalid-job-input");
        let store = PersistenceStore::new(fixture.paths.clone());
        let invalid_jobs = [
            PersistedJob {
                job_id: "open-with-exit".into(),
                operation: Operation::Scan,
                outcome: None,
                exit_code: Some(0),
                interrupted: false,
                recorded_at_unix_ms: 1,
                artifact_ids: Vec::new(),
            },
            PersistedJob {
                job_id: "terminal-without-exit".into(),
                operation: Operation::Scan,
                outcome: Some(JobOutcome::Succeeded),
                exit_code: None,
                interrupted: false,
                recorded_at_unix_ms: 2,
                artifact_ids: Vec::new(),
            },
            PersistedJob {
                job_id: "fake-interruption".into(),
                operation: Operation::Apply,
                outcome: Some(JobOutcome::Succeeded),
                exit_code: Some(0),
                interrupted: true,
                recorded_at_unix_ms: 3,
                artifact_ids: Vec::new(),
            },
            PersistedJob {
                job_id: "interrupted-with-exit".into(),
                operation: Operation::Apply,
                outcome: Some(JobOutcome::Cancelled),
                exit_code: Some(1),
                interrupted: true,
                recorded_at_unix_ms: 4,
                artifact_ids: Vec::new(),
            },
        ];

        for job in invalid_jobs {
            assert!(matches!(
                store.record_job(job),
                Err(PersistenceError::InvalidJob)
            ));
        }
    }

    #[test]
    fn omits_job_records_whose_invariants_were_tampered_on_disk() {
        let fixture = Fixture::new("invalid-job-disk");
        let store = PersistenceStore::new(fixture.paths.clone());
        store
            .record_job(PersistedJob {
                job_id: "job-valid-before-tamper".into(),
                operation: Operation::Scan,
                outcome: Some(JobOutcome::Succeeded),
                exit_code: Some(0),
                interrupted: false,
                recorded_at_unix_ms: 5,
                artifact_ids: Vec::new(),
            })
            .expect("record initially valid job");
        let mut disk: serde_json::Value =
            serde_json::from_slice(&fs::read(store.snapshot_path()).expect("read valid snapshot"))
                .expect("parse valid snapshot");
        disk["jobs"][0]["interrupted"] = json!(true);
        fs::write(
            store.snapshot_path(),
            serde_json::to_vec_pretty(&disk).expect("serialize tampered job"),
        )
        .expect("write tampered job");

        let history = store
            .job_history(HistoryPageRequest {
                page: 0,
                page_size: 25,
            })
            .expect("load sanitized history");

        assert_eq!(history.total, 0);
        assert!(history.entries.is_empty());
    }

    #[test]
    fn returns_terminal_job_history_in_bounded_pages() {
        let fixture = Fixture::new("history-page");
        let store = PersistenceStore::new(fixture.paths.clone());
        for (id, recorded_at) in [("job-1", 1), ("job-2", 2), ("job-3", 3)] {
            store
                .record_job(PersistedJob {
                    job_id: id.into(),
                    operation: Operation::Scan,
                    outcome: Some(JobOutcome::Succeeded),
                    exit_code: Some(0),
                    interrupted: false,
                    recorded_at_unix_ms: recorded_at,
                    artifact_ids: Vec::new(),
                })
                .expect("record terminal job");
        }

        let page = store
            .job_history(HistoryPageRequest {
                page: 1,
                page_size: 2,
            })
            .expect("load second page");

        assert_eq!(page.total, 3);
        assert_eq!(page.total_pages, 2);
        assert_eq!(page.entries.len(), 1);
        assert_eq!(page.entries[0].job_id, "job-1");
        assert!(page.entries.iter().all(|job| job.outcome.is_some()));
    }

    #[test]
    fn hydration_and_mutation_results_never_serialize_jobs_or_artifact_registry() {
        let fixture = Fixture::new("bounded-hydration");
        let store = PersistenceStore::new(fixture.paths.clone());

        let hydration = serde_json::to_value(store.load().expect("load hydration"))
            .expect("serialize hydration");
        let mutation = serde_json::to_value(
            store
                .save_preferences(SafePreferences::default())
                .expect("save preferences"),
        )
        .expect("serialize mutation result");

        for value in [hydration, mutation] {
            assert!(value.get("registeredArtifacts").is_none());
            assert!(value.get("jobs").is_none());
            assert!(value.get("preferences").is_some());
            assert!(value.get("recentProjects").is_some());
        }
    }

    #[test]
    fn startup_recovery_commits_interrupted_terminal_state_to_disk() {
        let fixture = Fixture::new("startup-recovery");
        let store = PersistenceStore::new(fixture.paths.clone());
        store
            .record_job(PersistedJob {
                job_id: "job-crashed".into(),
                operation: Operation::Apply,
                outcome: None,
                exit_code: None,
                interrupted: false,
                recorded_at_unix_ms: 7,
                artifact_ids: Vec::new(),
            })
            .expect("record unfinished job");

        store.recover_on_startup().expect("recover startup state");

        let disk: serde_json::Value = serde_json::from_slice(
            &fs::read(store.snapshot_path()).expect("read recovered snapshot"),
        )
        .expect("parse recovered snapshot");
        assert_eq!(disk["jobs"][0]["outcome"], "cancelled");
        assert_eq!(disk["jobs"][0]["interrupted"], true);
    }

    #[test]
    fn startup_quarantines_corrupt_snapshot_and_replaces_it_with_safe_defaults() {
        let fixture = Fixture::new("corrupt-quarantine");
        let store = PersistenceStore::new(fixture.paths.clone());
        fs::write(store.snapshot_path(), b"{not-json").expect("write corrupt snapshot");

        store
            .recover_on_startup()
            .expect("quarantine optional corrupt state");

        let recovered = store.load_snapshot().expect("load fresh snapshot");
        assert_eq!(recovered.preferences, SafePreferences::default());
        assert!(recovered.jobs.is_empty());
        assert!(recovered.registered_artifacts.is_empty());
        let quarantined = quarantine_files(&fixture.paths.state_dir);
        assert_eq!(quarantined.len(), 1);
        assert_eq!(
            fs::read(&quarantined[0]).expect("read quarantine"),
            b"{not-json"
        );
    }

    #[test]
    fn startup_quarantines_unsupported_snapshot_version_inside_managed_state() {
        let fixture = Fixture::new("version-quarantine");
        let store = PersistenceStore::new(fixture.paths.clone());
        fs::write(
            store.snapshot_path(),
            serde_json::to_vec_pretty(&json!({
                "schemaVersion": 99,
                "preferences": SafePreferences::default(),
                "recentProjects": [],
                "registeredArtifacts": [],
                "jobs": []
            }))
            .expect("serialize unsupported snapshot"),
        )
        .expect("write unsupported snapshot");

        store
            .recover_on_startup()
            .expect("quarantine unsupported state");

        assert_eq!(store.load().expect("load replacement").schema_version, 1);
        let quarantined = quarantine_files(&fixture.paths.state_dir);
        assert_eq!(quarantined.len(), 1);
        assert!(quarantined[0].starts_with(&fixture.paths.state_dir));
    }

    fn quarantine_files(state_dir: &Path) -> Vec<PathBuf> {
        fs::read_dir(state_dir)
            .expect("read state directory")
            .filter_map(Result::ok)
            .map(|entry| entry.path())
            .filter(|path| {
                path.file_name()
                    .is_some_and(|name| name.to_string_lossy().starts_with("snapshot-v1.invalid-"))
            })
            .collect()
    }

    struct Fixture {
        root: PathBuf,
        paths: AppPaths,
    }

    impl Fixture {
        fn new(label: &str) -> Self {
            let suffix = FIXTURE_COUNTER.fetch_add(1, Ordering::Relaxed);
            let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
                .join(".task-11-tests")
                .join(format!("{label}-{}-{suffix}", std::process::id()));
            let _ = fs::remove_dir_all(&root);
            let paths = AppPaths::from_roots(root.join("appdata"), root.join("documents"));
            fs::create_dir_all(&paths.projects_dir).expect("create managed projects");
            fs::create_dir_all(&paths.state_dir).expect("create managed state");
            Self { root, paths }
        }

        fn project(&self, project_id: &str) -> PathBuf {
            self.paths.projects_dir.join(project_id)
        }
    }

    impl Drop for Fixture {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.root);
            if let Some(parent) = self.root.parent() {
                let _ = fs::remove_dir(parent);
            }
        }
    }
}
