use crate::commands::args::SidecarCommand;
use crate::contracts::{JobEvent, JobOutcome, LogLevel, Operation, SafeCommandError};
use crate::events::{parse_worker_line, ParsedWorkerLine};
use crate::jobs::runner::{JobControl, JobRunner, RunnerEvent};
use serde::Serialize;
use std::collections::{HashMap, HashSet};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{mpsc, Arc, Mutex};
use thiserror::Error;

#[derive(Debug, Clone, PartialEq, Eq, Hash, Serialize)]
#[serde(transparent)]
pub struct JobId(String);

impl JobId {
    pub fn as_str(&self) -> &str {
        &self.0
    }
}

impl From<&str> for JobId {
    fn from(value: &str) -> Self {
        Self(value.to_owned())
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub enum CancelResult {
    Cancelled,
    AlreadyCancelled,
    UnknownJob,
    Failed(String),
}

#[derive(Debug, Error, PartialEq, Eq)]
pub enum SupervisorError {
    #[error("a conflicting job is already active")]
    Busy,
    #[error("could not spawn sidecar: {0}")]
    Spawn(String),
    #[error("artifact root is not an existing project directory")]
    InvalidArtifactRoot,
    #[error("pre-spawn validation rejected the job: {0}")]
    Preflight(String),
    #[error("{0}")]
    SafePreflight(SafeCommandError),
}

pub trait JobEventSink: Send + 'static {
    fn send(&self, event: JobEvent);
}

impl JobEventSink for mpsc::Sender<JobEvent> {
    fn send(&self, event: JobEvent) {
        let _ = mpsc::Sender::send(self, event);
    }
}

impl JobEventSink for tauri::ipc::Channel<JobEvent> {
    fn send(&self, event: JobEvent) {
        let _ = tauri::ipc::Channel::send(self, event);
    }
}

#[derive(Clone)]
pub struct JobSupervisor {
    inner: Arc<SupervisorState>,
}

struct SupervisorState {
    runner: Arc<dyn JobRunner>,
    next_id: AtomicU64,
    active: Mutex<HashMap<JobId, ActiveJob>>,
}

struct ActiveJob {
    control: Arc<dyn JobControl>,
    cancellation: CancellationState,
}

enum CancellationState {
    Active,
    Cancelled,
    Failed(String),
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ArtifactValidator {
    project_root: PathBuf,
}

impl ArtifactValidator {
    pub fn from_project_root(project_root: &Path) -> Result<Self, SupervisorError> {
        let project_root = project_root
            .canonicalize()
            .map_err(|_| SupervisorError::InvalidArtifactRoot)?;
        if !project_root.is_dir() {
            return Err(SupervisorError::InvalidArtifactRoot);
        }
        Ok(Self { project_root })
    }

    pub fn accepts(&self, artifact: &Path) -> bool {
        artifact
            .canonicalize()
            .ok()
            .is_some_and(|path| path.is_file() && path.starts_with(&self.project_root))
    }
}

impl JobSupervisor {
    pub fn new(runner: Arc<dyn JobRunner>) -> Self {
        Self {
            inner: Arc::new(SupervisorState {
                runner,
                next_id: AtomicU64::new(1),
                active: Mutex::new(HashMap::new()),
            }),
        }
    }

    pub fn start<S: JobEventSink>(
        &self,
        operation: Operation,
        command: SidecarCommand,
        artifact_validator: ArtifactValidator,
        sink: S,
    ) -> Result<JobId, SupervisorError> {
        self.start_after_preflight(operation, artifact_validator, sink, || Ok(command))
    }

    /// Runs a final validation while holding the scheduler admission lock and invokes the
    /// sidecar runner immediately afterwards. Callers use this for input whose integrity must
    /// still hold at the process-spawn boundary.
    pub fn start_after_preflight<S: JobEventSink, F>(
        &self,
        operation: Operation,
        artifact_validator: ArtifactValidator,
        sink: S,
        preflight: F,
    ) -> Result<JobId, SupervisorError>
    where
        F: FnOnce() -> Result<SidecarCommand, SupervisorError>,
    {
        let mut active = self
            .inner
            .active
            .lock()
            .expect("job supervisor lock poisoned");
        if !active.is_empty() {
            return Err(SupervisorError::Busy);
        }
        let command = preflight()?;
        let spawned = self
            .inner
            .runner
            .spawn(command.clone())
            .map_err(|error| SupervisorError::Spawn(error.to_string()))?;
        let job_id = JobId(format!(
            "job-{}",
            self.inner.next_id.fetch_add(1, Ordering::Relaxed)
        ));
        active.insert(
            job_id.clone(),
            ActiveJob {
                control: spawned.control,
                cancellation: CancellationState::Active,
            },
        );
        drop(active);

        sink.send(JobEvent::Started {
            job_id: job_id.as_str().into(),
            operation,
        });
        let inner = self.inner.clone();
        let worker_job_id = job_id.clone();
        std::thread::spawn(move || {
            supervise(
                inner,
                worker_job_id,
                operation,
                command,
                artifact_validator,
                spawned.process,
                sink,
            )
        });
        Ok(job_id)
    }

    pub fn cancel(&self, job_id: &JobId) -> CancelResult {
        let mut active = self
            .inner
            .active
            .lock()
            .expect("job supervisor lock poisoned");
        let Some(job) = active.get_mut(job_id) else {
            return CancelResult::UnknownJob;
        };
        match &job.cancellation {
            CancellationState::Cancelled => return CancelResult::AlreadyCancelled,
            CancellationState::Failed(message) => return CancelResult::Failed(message.clone()),
            CancellationState::Active => {}
        }
        match job.control.cancel() {
            Ok(true) => {
                job.cancellation = CancellationState::Cancelled;
                CancelResult::Cancelled
            }
            Ok(false) => {
                let message = "sidecar is no longer cancellable".to_owned();
                job.cancellation = CancellationState::Failed(message.clone());
                CancelResult::Failed(message)
            }
            Err(error) => {
                let message = error.to_string();
                job.cancellation = CancellationState::Failed(message.clone());
                CancelResult::Failed(message)
            }
        }
    }

    pub fn active_count(&self) -> usize {
        self.inner
            .active
            .lock()
            .expect("job supervisor lock poisoned")
            .len()
    }
}

fn supervise<S: JobEventSink>(
    state: Arc<SupervisorState>,
    job_id: JobId,
    operation: Operation,
    command: SidecarCommand,
    artifact_validator: ArtifactValidator,
    mut process: Box<dyn crate::jobs::runner::RunningJob>,
    sink: S,
) {
    let mut artifacts = HashSet::new();
    let mut exit_code = 1;
    while let Some(event) = process.next_event() {
        match event {
            RunnerEvent::Stdout(line) => emit_worker_line(
                &sink,
                &job_id,
                &artifact_validator,
                &command.required_artifact_kinds,
                &mut artifacts,
                line,
            ),
            RunnerEvent::Stderr(message) => sink.send(JobEvent::Log {
                job_id: job_id.as_str().into(),
                message,
                level: LogLevel::Error,
            }),
            RunnerEvent::Error(message) => sink.send(JobEvent::Log {
                job_id: job_id.as_str().into(),
                message,
                level: LogLevel::Error,
            }),
            RunnerEvent::Exited(code) => {
                exit_code = code;
                break;
            }
        }
    }
    let cancelled = matches!(
        state
            .active
            .lock()
            .expect("job supervisor lock poisoned")
            .remove(&job_id)
            .map(|job| job.cancellation),
        Some(CancellationState::Cancelled)
    );
    let outcome = terminal_outcome(
        operation,
        exit_code,
        &command.required_artifact_kinds,
        &artifacts,
        cancelled,
    );
    sink.send(JobEvent::Finished {
        job_id: job_id.as_str().into(),
        outcome,
        exit_code,
    });
}

fn emit_worker_line<S: JobEventSink>(
    sink: &S,
    job_id: &JobId,
    artifact_validator: &ArtifactValidator,
    allowed_artifact_kinds: &[&str],
    artifacts: &mut HashSet<String>,
    line: String,
) {
    match parse_worker_line(&line) {
        ParsedWorkerLine::Progress { completed, total } => sink.send(JobEvent::Progress {
            job_id: job_id.as_str().into(),
            completed,
            total,
        }),
        ParsedWorkerLine::Artifact { kind, path } => {
            let artifact = PathBuf::from(&path);
            if allowed_artifact_kinds.contains(&kind.as_str())
                && artifact_validator.accepts(&artifact)
            {
                artifacts.insert(kind.clone());
                sink.send(JobEvent::Artifact {
                    job_id: job_id.as_str().into(),
                    kind,
                    path: artifact,
                });
            } else {
                let reason = if allowed_artifact_kinds.contains(&kind.as_str()) {
                    "artifact path"
                } else {
                    "artifact kind"
                };
                sink.send(JobEvent::Log {
                    job_id: job_id.as_str().into(),
                    message: format!("ignored invalid worker {reason}: {path}"),
                    level: LogLevel::Warning,
                });
            }
        }
        ParsedWorkerLine::Summary { outcome, counts } => sink.send(JobEvent::Summary {
            job_id: job_id.as_str().into(),
            outcome,
            counts,
        }),
        ParsedWorkerLine::Error { message, exit_code } => sink.send(JobEvent::Error {
            job_id: job_id.as_str().into(),
            message,
            exit_code,
        }),
        ParsedWorkerLine::Warning(message) => sink.send(JobEvent::Log {
            job_id: job_id.as_str().into(),
            message,
            level: LogLevel::Warning,
        }),
        ParsedWorkerLine::Log { message, level } => sink.send(JobEvent::Log {
            job_id: job_id.as_str().into(),
            message,
            level,
        }),
    }
}

fn terminal_outcome(
    operation: Operation,
    exit_code: i32,
    required_artifact_kinds: &[&str],
    artifacts: &HashSet<String>,
    cancelled: bool,
) -> JobOutcome {
    if cancelled {
        return JobOutcome::Cancelled;
    }
    if operation == Operation::NoTokens && exit_code == 1 && artifacts.contains("pendingReport") {
        return JobOutcome::NeedsReview;
    }
    if exit_code == 0
        && required_artifact_kinds
            .iter()
            .all(|kind| artifacts.contains(*kind))
    {
        JobOutcome::Succeeded
    } else {
        JobOutcome::Failed
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::commands::args::{SidecarCommand, SidecarProgram};
    use crate::contracts::{JobEvent, JobOutcome, Operation};
    use crate::jobs::runner::{JobControl, JobRunner, RunnerError, RunnerEvent, SpawnedJob};
    use std::collections::VecDeque;
    use std::ffi::OsString;
    use std::path::PathBuf;
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::{mpsc, Arc, Condvar, Mutex};
    use std::time::Duration;

    #[test]
    fn streams_started_progress_and_finished_events() {
        let runner = FakeRunner::scripted(vec![
            RunnerEvent::Stdout(
                r#"{"schemaVersion":1,"event":"progress","completed":1,"total":2}"#.into(),
            ),
            artifact_event("scanJsonl"),
            RunnerEvent::Exited(0),
        ]);
        let supervisor = JobSupervisor::new(Arc::new(runner));
        let (sender, receiver) = mpsc::channel();

        let job_id = supervisor
            .start(
                Operation::Scan,
                command(&["scanJsonl"]),
                validator(),
                sender,
            )
            .expect("start");
        assert!(job_id.as_str().starts_with("job-"));
        let events = collect(&receiver);
        assert!(
            matches!(events.first(), Some(JobEvent::Started { job_id: event_job_id, operation: Operation::Scan }) if event_job_id == job_id.as_str())
        );
        assert!(events
            .windows(2)
            .all(|pair| !matches!(pair[1], JobEvent::Started { .. })));
        assert!(events.iter().all(|event| event.job_id() == job_id.as_str()));
        assert!(matches!(
            events.last(),
            Some(JobEvent::Finished {
                outcome: JobOutcome::Succeeded,
                exit_code: 0,
                ..
            })
        ));
    }

    #[test]
    fn reports_spawn_failure_without_registering_a_job() {
        let supervisor = JobSupervisor::new(Arc::new(FakeRunner::failing("sidecar missing")));
        let (sender, _receiver) = mpsc::channel();

        assert!(matches!(
            supervisor.start(
                Operation::Scan,
                command(&["scanJsonl"]),
                validator(),
                sender
            ),
            Err(SupervisorError::Spawn(_))
        ));
        assert_eq!(supervisor.active_count(), 0);
    }

    #[test]
    fn rejects_a_conflicting_second_job_until_the_owned_job_is_cancelled() {
        let runner = FakeRunner::blocking();
        let supervisor = JobSupervisor::new(Arc::new(runner));
        let (sender, receiver) = mpsc::channel();
        let job_id = supervisor
            .start(
                Operation::Scan,
                command(&["scanJsonl"]),
                validator(),
                sender,
            )
            .expect("start");
        assert!(matches!(
            receiver.recv_timeout(Duration::from_secs(1)),
            Ok(JobEvent::Started { .. })
        ));

        let (second_sender, _second_receiver) = mpsc::channel();
        assert_eq!(
            supervisor.start(
                Operation::Translate,
                command(&["translationCsv"]),
                validator(),
                second_sender
            ),
            Err(SupervisorError::Busy)
        );
        assert_eq!(supervisor.cancel(&job_id), CancelResult::Cancelled);
        assert_eq!(supervisor.cancel(&job_id), CancelResult::AlreadyCancelled);
        assert_eq!(
            supervisor.cancel(&JobId::from("job-unknown")),
            CancelResult::UnknownJob
        );
        assert!(collect(&receiver).iter().any(|event| matches!(
            event,
            JobEvent::Finished {
                outcome: JobOutcome::Cancelled,
                ..
            }
        )));
    }

    #[test]
    fn preserves_partial_output_and_marks_unknown_nonzero_exit_as_failed() {
        let supervisor = JobSupervisor::new(Arc::new(FakeRunner::scripted(vec![
            RunnerEvent::Stdout("partial output".into()),
            RunnerEvent::Stderr("worker warning".into()),
            RunnerEvent::Exited(12),
        ])));
        let (sender, receiver) = mpsc::channel();
        supervisor
            .start(
                Operation::Translate,
                command(&["translationCsv"]),
                validator(),
                sender,
            )
            .expect("start");

        let events = collect(&receiver);
        assert!(events.iter().any(
            |event| matches!(event, JobEvent::Log { message, .. } if message == "partial output")
        ));
        assert!(events.iter().any(|event| matches!(event, JobEvent::Log { message, level: crate::contracts::LogLevel::Error, .. } if message == "worker warning")));
        assert!(events.iter().any(|event| matches!(
            event,
            JobEvent::Finished {
                outcome: JobOutcome::Failed,
                exit_code: 12,
                ..
            }
        )));
    }

    #[test]
    fn maps_no_tokens_exit_one_with_pending_report_to_needs_review() {
        let supervisor = JobSupervisor::new(Arc::new(FakeRunner::scripted(vec![
            artifact_event("noTokensCsv"),
            artifact_event("pendingReport"),
            RunnerEvent::Exited(1),
        ])));
        let (sender, receiver) = mpsc::channel();
        supervisor
            .start(
                Operation::NoTokens,
                command(&["noTokensCsv", "pendingReport"]),
                validator(),
                sender,
            )
            .expect("start");

        assert!(collect(&receiver).iter().any(|event| matches!(
            event,
            JobEvent::Finished {
                outcome: JobOutcome::NeedsReview,
                exit_code: 1,
                ..
            }
        )));
    }

    #[test]
    fn rejects_zero_exit_without_the_required_artifact() {
        let supervisor =
            JobSupervisor::new(Arc::new(FakeRunner::scripted(vec![RunnerEvent::Exited(0)])));
        let (sender, receiver) = mpsc::channel();
        supervisor
            .start(
                Operation::Scan,
                command(&["scanJsonl"]),
                validator(),
                sender,
            )
            .expect("start");

        assert!(collect(&receiver).iter().any(|event| matches!(
            event,
            JobEvent::Finished {
                outcome: JobOutcome::Failed,
                exit_code: 0,
                ..
            }
        )));
    }

    #[test]
    fn declared_artifacts_must_exist_inside_the_controlled_project_root() {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..");
        let inside = root.join("translation_reference/tests/fixtures/report/sample_scan.jsonl");
        let outside_root = root.join("desktop");
        let validator = ArtifactValidator::from_project_root(&root).expect("controlled root");

        assert!(validator.accepts(&inside));
        assert!(!validator
            .accepts(&root.join("translation_reference/tests/fixtures/report/missing.jsonl")));
        assert!(!ArtifactValidator::from_project_root(&outside_root)
            .expect("controlled root")
            .accepts(&inside));
    }

    #[test]
    fn declared_missing_or_outside_artifact_cannot_finish_successfully() {
        let root = project_root();
        let scoped_root = root.join("desktop");
        let outside = root.join("translation_reference/tests/fixtures/report/sample_scan.jsonl");
        let missing = scoped_root.join("not-created.jsonl");

        for path in [outside, missing] {
            let supervisor = JobSupervisor::new(Arc::new(FakeRunner::scripted(vec![
                artifact_event_at("scanJsonl", &path),
                RunnerEvent::Exited(0),
            ])));
            let (sender, receiver) = mpsc::channel();
            supervisor
                .start(
                    Operation::Scan,
                    command(&["scanJsonl"]),
                    ArtifactValidator::from_project_root(&scoped_root).expect("controlled root"),
                    sender,
                )
                .expect("start");

            assert!(collect(&receiver).iter().any(|event| matches!(
                event,
                JobEvent::Finished {
                    outcome: JobOutcome::Failed,
                    exit_code: 0,
                    ..
                }
            )));
        }
    }

    #[test]
    fn artifact_kinds_not_declared_by_the_operation_are_ignored() {
        let supervisor = JobSupervisor::new(Arc::new(FakeRunner::scripted(vec![
            artifact_event("translationCsv"),
            RunnerEvent::Exited(0),
        ])));
        let (sender, receiver) = mpsc::channel();
        supervisor
            .start(
                Operation::Scan,
                command(&["scanJsonl"]),
                validator(),
                sender,
            )
            .expect("start");

        let events = collect(&receiver);
        assert!(!events
            .iter()
            .any(|event| matches!(event, JobEvent::Artifact { .. })));
        assert!(events.iter().any(|event| matches!(
            event,
            JobEvent::Log { level: LogLevel::Warning, message, .. }
                if message.contains("artifact kind")
        )));
    }

    #[test]
    fn cancellation_failure_is_reported_without_marking_the_job_cancelled() {
        let control = Arc::new(FailingControl::default());
        let supervisor = JobSupervisor::new(Arc::new(FailingRunner {
            control: control.clone(),
        }));
        let (sender, receiver) = mpsc::channel();
        let job_id = supervisor
            .start(
                Operation::Scan,
                command(&["scanJsonl"]),
                validator(),
                sender,
            )
            .expect("start");
        assert!(matches!(
            receiver.recv_timeout(Duration::from_secs(1)),
            Ok(JobEvent::Started { .. })
        ));

        assert!(matches!(
            supervisor.cancel(&job_id),
            CancelResult::Failed(message) if message.contains("kill denied")
        ));
        assert_eq!(supervisor.active_count(), 1);
        control.release();
    }

    fn command(required_artifact_kinds: &[&'static str]) -> SidecarCommand {
        SidecarCommand {
            program: SidecarProgram::Extractor,
            args: vec![OsString::from("--events-jsonl")],
            required_artifact_kinds: required_artifact_kinds.to_vec(),
        }
    }

    fn project_root() -> PathBuf {
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..")
    }

    fn validator() -> ArtifactValidator {
        ArtifactValidator::from_project_root(&project_root()).expect("controlled root")
    }

    fn artifact_event(kind: &str) -> RunnerEvent {
        let path =
            project_root().join("translation_reference/tests/fixtures/report/sample_scan.jsonl");
        artifact_event_at(kind, &path)
    }

    fn artifact_event_at(kind: &str, path: &std::path::Path) -> RunnerEvent {
        RunnerEvent::Stdout(
            serde_json::json!({
                "schemaVersion": 1,
                "event": "artifact",
                "kind": kind,
                "path": path,
            })
            .to_string(),
        )
    }

    fn collect(receiver: &mpsc::Receiver<JobEvent>) -> Vec<JobEvent> {
        let mut events = Vec::new();
        while let Ok(event) = receiver.recv_timeout(Duration::from_secs(1)) {
            let finished = matches!(event, JobEvent::Finished { .. });
            events.push(event);
            if finished {
                break;
            }
        }
        events
    }

    #[derive(Clone)]
    struct FakeRunner {
        state: Arc<Mutex<FakeState>>,
    }

    enum FakeState {
        Script(VecDeque<RunnerEvent>),
        Fail(String),
        Block,
    }

    impl FakeRunner {
        fn scripted(events: Vec<RunnerEvent>) -> Self {
            Self {
                state: Arc::new(Mutex::new(FakeState::Script(events.into()))),
            }
        }
        fn failing(message: &str) -> Self {
            Self {
                state: Arc::new(Mutex::new(FakeState::Fail(message.into()))),
            }
        }
        fn blocking() -> Self {
            Self {
                state: Arc::new(Mutex::new(FakeState::Block)),
            }
        }
    }

    impl JobRunner for FakeRunner {
        fn spawn(&self, _command: SidecarCommand) -> Result<SpawnedJob, RunnerError> {
            match &mut *self.state.lock().expect("lock") {
                FakeState::Script(events) => Ok(SpawnedJob::new(
                    Box::new(ScriptedJob {
                        events: std::mem::take(events),
                    }),
                    Arc::new(FakeControl::default()),
                )),
                FakeState::Fail(message) => Err(RunnerError::Spawn(message.clone())),
                FakeState::Block => {
                    let control = Arc::new(FakeControl::default());
                    Ok(SpawnedJob::new(
                        Box::new(BlockingJob {
                            control: control.clone(),
                        }),
                        control,
                    ))
                }
            }
        }
    }

    struct FailingRunner {
        control: Arc<FailingControl>,
    }

    impl JobRunner for FailingRunner {
        fn spawn(&self, _command: SidecarCommand) -> Result<SpawnedJob, RunnerError> {
            Ok(SpawnedJob::new(
                Box::new(FailingJob {
                    control: self.control.clone(),
                    exited: false,
                }),
                self.control.clone(),
            ))
        }
    }

    struct ScriptedJob {
        events: VecDeque<RunnerEvent>,
    }
    impl crate::jobs::runner::RunningJob for ScriptedJob {
        fn next_event(&mut self) -> Option<RunnerEvent> {
            self.events.pop_front()
        }
    }

    struct BlockingJob {
        control: Arc<FakeControl>,
    }
    impl crate::jobs::runner::RunningJob for BlockingJob {
        fn next_event(&mut self) -> Option<RunnerEvent> {
            let mut cancelled = self.control.cancelled.lock().expect("lock");
            while !*cancelled {
                cancelled = self.control.wake.wait(cancelled).expect("wait");
            }
            Some(RunnerEvent::Exited(137))
        }
    }

    struct FailingJob {
        control: Arc<FailingControl>,
        exited: bool,
    }

    impl crate::jobs::runner::RunningJob for FailingJob {
        fn next_event(&mut self) -> Option<RunnerEvent> {
            if self.exited {
                return None;
            }
            let mut released = self.control.released.lock().expect("lock");
            while !*released {
                released = self.control.wake.wait(released).expect("wait");
            }
            self.exited = true;
            Some(RunnerEvent::Exited(0))
        }
    }

    #[derive(Default)]
    struct FakeControl {
        cancelled: Mutex<bool>,
        wake: Condvar,
        was_cancelled: AtomicBool,
    }
    impl JobControl for FakeControl {
        fn cancel(&self) -> Result<bool, RunnerError> {
            if self.was_cancelled.swap(true, Ordering::SeqCst) {
                return Ok(false);
            }
            *self.cancelled.lock().expect("lock") = true;
            self.wake.notify_all();
            Ok(true)
        }
    }

    #[derive(Default)]
    struct FailingControl {
        released: Mutex<bool>,
        wake: Condvar,
    }

    impl FailingControl {
        fn release(&self) {
            *self.released.lock().expect("lock") = true;
            self.wake.notify_all();
        }
    }

    impl JobControl for FailingControl {
        fn cancel(&self) -> Result<bool, RunnerError> {
            Err(RunnerError::Cancel("kill denied".into()))
        }
    }
}
