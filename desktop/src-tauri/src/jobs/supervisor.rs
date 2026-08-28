use crate::commands::args::SidecarCommand;
use crate::contracts::{JobEvent, JobOutcome, LogLevel, Operation};
use crate::events::{parse_worker_line, ParsedWorkerLine};
use crate::jobs::runner::{JobControl, JobRunner, RunnerEvent};
use serde::Serialize;
use std::collections::{HashMap, HashSet};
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

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub enum CancelResult {
    Cancelled,
    AlreadyCancelled,
    UnknownJob,
}

#[derive(Debug, Error, PartialEq, Eq)]
pub enum SupervisorError {
    #[error("a conflicting job is already active")]
    Busy,
    #[error("could not spawn sidecar: {0}")]
    Spawn(String),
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
    cancelled: bool,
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
        sink: S,
    ) -> Result<JobId, SupervisorError> {
        let mut active = self
            .inner
            .active
            .lock()
            .expect("job supervisor lock poisoned");
        if !active.is_empty() {
            return Err(SupervisorError::Busy);
        }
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
                cancelled: false,
            },
        );
        drop(active);

        sink.send(JobEvent::Started { operation });
        let inner = self.inner.clone();
        let worker_job_id = job_id.clone();
        std::thread::spawn(move || {
            supervise(
                inner,
                worker_job_id,
                operation,
                command,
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
        if job.cancelled {
            return CancelResult::AlreadyCancelled;
        }
        match job.control.cancel() {
            Ok(true) => {
                job.cancelled = true;
                CancelResult::Cancelled
            }
            Ok(false) => {
                job.cancelled = true;
                CancelResult::AlreadyCancelled
            }
            Err(_) => CancelResult::AlreadyCancelled,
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
    mut process: Box<dyn crate::jobs::runner::RunningJob>,
    sink: S,
) {
    let mut artifacts = HashSet::new();
    let mut exit_code = 1;
    while let Some(event) = process.next_event() {
        match event {
            RunnerEvent::Stdout(line) => emit_worker_line(&sink, &mut artifacts, line),
            RunnerEvent::Stderr(message) => sink.send(JobEvent::Log {
                message,
                level: LogLevel::Error,
            }),
            RunnerEvent::Error(message) => sink.send(JobEvent::Log {
                message,
                level: LogLevel::Error,
            }),
            RunnerEvent::Exited(code) => {
                exit_code = code;
                break;
            }
        }
    }
    let cancelled = state
        .active
        .lock()
        .expect("job supervisor lock poisoned")
        .remove(&job_id)
        .is_some_and(|job| job.cancelled);
    let outcome = terminal_outcome(
        operation,
        exit_code,
        &command.required_artifact_kinds,
        &artifacts,
        cancelled,
    );
    sink.send(JobEvent::Finished { outcome, exit_code });
}

fn emit_worker_line<S: JobEventSink>(sink: &S, artifacts: &mut HashSet<String>, line: String) {
    match parse_worker_line(&line) {
        ParsedWorkerLine::Progress { completed, total } => {
            sink.send(JobEvent::Progress { completed, total })
        }
        ParsedWorkerLine::Artifact { kind, path } => {
            artifacts.insert(kind.clone());
            sink.send(JobEvent::Artifact {
                kind,
                path: path.into(),
            });
        }
        ParsedWorkerLine::Summary { outcome, counts } => {
            sink.send(JobEvent::Summary { outcome, counts })
        }
        ParsedWorkerLine::Error { message, exit_code } => {
            sink.send(JobEvent::Error { message, exit_code })
        }
        ParsedWorkerLine::Warning(message) => sink.send(JobEvent::Log {
            message,
            level: LogLevel::Warning,
        }),
        ParsedWorkerLine::Log { message, level } => sink.send(JobEvent::Log { message, level }),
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
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::{mpsc, Arc, Condvar, Mutex};
    use std::time::Duration;

    #[test]
    fn streams_started_progress_and_finished_events() {
        let runner = FakeRunner::scripted(vec![
            RunnerEvent::Stdout(r#"{"schemaVersion":1,"event":"progress","completed":1,"total":2}"#.into()),
            RunnerEvent::Stdout(r#"{"schemaVersion":1,"event":"artifact","kind":"scanJsonl","path":"C:/project/scan.jsonl"}"#.into()),
            RunnerEvent::Exited(0),
        ]);
        let supervisor = JobSupervisor::new(Arc::new(runner));
        let (sender, receiver) = mpsc::channel();

        let job_id = supervisor
            .start(Operation::Scan, command(&["scanJsonl"]), sender)
            .expect("start");
        assert!(job_id.as_str().starts_with("job-"));
        assert_eq!(
            collect(&receiver),
            vec![
                JobEvent::Started {
                    operation: Operation::Scan
                },
                JobEvent::Progress {
                    completed: 1,
                    total: 2
                },
                JobEvent::Artifact {
                    kind: "scanJsonl".into(),
                    path: "C:/project/scan.jsonl".into()
                },
                JobEvent::Finished {
                    outcome: JobOutcome::Succeeded,
                    exit_code: 0
                },
            ]
        );
    }

    #[test]
    fn reports_spawn_failure_without_registering_a_job() {
        let supervisor = JobSupervisor::new(Arc::new(FakeRunner::failing("sidecar missing")));
        let (sender, _receiver) = mpsc::channel();

        assert!(matches!(
            supervisor.start(Operation::Scan, command(&["scanJsonl"]), sender),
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
            .start(Operation::Scan, command(&["scanJsonl"]), sender)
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
            .start(Operation::Translate, command(&["translationCsv"]), sender)
            .expect("start");

        let events = collect(&receiver);
        assert!(events.iter().any(
            |event| matches!(event, JobEvent::Log { message, .. } if message == "partial output")
        ));
        assert!(events.iter().any(|event| matches!(event, JobEvent::Log { message, level: crate::contracts::LogLevel::Error } if message == "worker warning")));
        assert!(events.iter().any(|event| matches!(
            event,
            JobEvent::Finished {
                outcome: JobOutcome::Failed,
                exit_code: 12
            }
        )));
    }

    #[test]
    fn maps_no_tokens_exit_one_with_pending_report_to_needs_review() {
        let supervisor = JobSupervisor::new(Arc::new(FakeRunner::scripted(vec![
            RunnerEvent::Stdout(r#"{"schemaVersion":1,"event":"artifact","kind":"noTokensCsv","path":"C:/project/no_tokens.csv"}"#.into()),
            RunnerEvent::Stdout(r#"{"schemaVersion":1,"event":"artifact","kind":"pendingReport","path":"C:/project/pendencias.md"}"#.into()),
            RunnerEvent::Exited(1),
        ])));
        let (sender, receiver) = mpsc::channel();
        supervisor
            .start(
                Operation::NoTokens,
                command(&["noTokensCsv", "pendingReport"]),
                sender,
            )
            .expect("start");

        assert!(collect(&receiver).iter().any(|event| matches!(
            event,
            JobEvent::Finished {
                outcome: JobOutcome::NeedsReview,
                exit_code: 1
            }
        )));
    }

    #[test]
    fn rejects_zero_exit_without_the_required_artifact() {
        let supervisor =
            JobSupervisor::new(Arc::new(FakeRunner::scripted(vec![RunnerEvent::Exited(0)])));
        let (sender, receiver) = mpsc::channel();
        supervisor
            .start(Operation::Scan, command(&["scanJsonl"]), sender)
            .expect("start");

        assert!(collect(&receiver).iter().any(|event| matches!(
            event,
            JobEvent::Finished {
                outcome: JobOutcome::Failed,
                exit_code: 0
            }
        )));
    }

    fn command(required_artifact_kinds: &[&'static str]) -> SidecarCommand {
        SidecarCommand {
            program: SidecarProgram::Extractor,
            args: vec![OsString::from("--events-jsonl")],
            required_artifact_kinds: required_artifact_kinds.to_vec(),
        }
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
}
