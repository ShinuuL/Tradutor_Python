use std::collections::VecDeque;
use std::ffi::OsString;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Condvar, Mutex};
use tradutordgames_desktop_lib::commands::args::{SidecarCommand, SidecarProgram};
use tradutordgames_desktop_lib::jobs::runner::{
    JobControl, JobRunner, RunnerError, RunnerEvent, RunningJob, SpawnedJob,
};

pub struct DeterministicFakeWorker {
    expected_command: ExpectedCommand,
    scenario: Mutex<Option<Scenario>>,
}

struct ExpectedCommand {
    program: SidecarProgram,
    args: &'static [&'static str],
}

enum Scenario {
    Scripted(VecDeque<RunnerEvent>),
    Cancellable,
}

impl DeterministicFakeWorker {
    pub fn successful_scan(artifact: PathBuf) -> Self {
        Self::scripted(
            ExpectedCommand {
                program: SidecarProgram::Extractor,
                args: &["fixture-root", "--out", "fixture-output", "--events-jsonl"],
            },
            [
                stdout(serde_json::json!({
                    "schemaVersion": 1,
                    "event": "progress",
                    "completed": 1,
                    "total": 2
                })),
                stdout(serde_json::json!({
                    "schemaVersion": 1,
                    "event": "log",
                    "message": "fixture log",
                    "level": "info"
                })),
                RunnerEvent::Stderr("fixture stderr".to_owned()),
                artifact_event("scanJsonl", artifact),
                RunnerEvent::Stdout("{malformed-json".to_owned()),
                stdout(serde_json::json!({
                    "schemaVersion": 1,
                    "event": "summary",
                    "outcome": "succeeded",
                    "counts": {"entries": 1}
                })),
                RunnerEvent::Exited(0),
            ],
        )
    }

    pub fn needs_review(csv: PathBuf, report: PathBuf) -> Self {
        Self::scripted(
            ExpectedCommand {
                program: SidecarProgram::Translator,
                args: &[
                    "no-tokens",
                    "--scan",
                    "fixture-scan",
                    "--out-dir",
                    "fixture-output",
                    "--events-jsonl",
                ],
            },
            [
                artifact_event("noTokensCsv", csv),
                artifact_event("pendingReport", report),
                stdout(serde_json::json!({
                    "schemaVersion": 1,
                    "event": "summary",
                    "outcome": "needs_review",
                    "counts": {"pending": 1}
                })),
                RunnerEvent::Exited(1),
            ],
        )
    }

    pub fn failed(exit_code: i32) -> Self {
        Self::scripted(
            ExpectedCommand {
                program: SidecarProgram::Translator,
                args: &[
                    "fixture-scan",
                    "--out-dir",
                    "fixture-output",
                    "--events-jsonl",
                ],
            },
            [
                stdout(serde_json::json!({
                    "schemaVersion": 1,
                    "event": "error",
                    "message": "fixture failure",
                    "exitCode": exit_code
                })),
                stdout(serde_json::json!({
                    "schemaVersion": 1,
                    "event": "summary",
                    "outcome": "failed",
                    "counts": {}
                })),
                RunnerEvent::Exited(exit_code),
            ],
        )
    }

    pub fn cancellable() -> Self {
        Self {
            expected_command: ExpectedCommand {
                program: SidecarProgram::Translator,
                args: &[
                    "fixture-scan",
                    "--out-dir",
                    "fixture-output",
                    "--events-jsonl",
                ],
            },
            scenario: Mutex::new(Some(Scenario::Cancellable)),
        }
    }

    fn scripted(
        expected_command: ExpectedCommand,
        events: impl IntoIterator<Item = RunnerEvent>,
    ) -> Self {
        Self {
            expected_command,
            scenario: Mutex::new(Some(Scenario::Scripted(events.into_iter().collect()))),
        }
    }
}

impl JobRunner for DeterministicFakeWorker {
    fn spawn(&self, command: SidecarCommand) -> Result<SpawnedJob, RunnerError> {
        if command.program != self.expected_command.program {
            return Err(RunnerError::Spawn(
                "fake worker received the wrong sidecar program".to_owned(),
            ));
        }
        let expected_args = self
            .expected_command
            .args
            .iter()
            .map(OsString::from)
            .collect::<Vec<_>>();
        if command.args != expected_args {
            return Err(RunnerError::Spawn(
                "fake worker received unexpected sidecar arguments".to_owned(),
            ));
        }
        let scenario = self
            .scenario
            .lock()
            .map_err(|_| RunnerError::Spawn("fake worker lock poisoned".to_owned()))?
            .take()
            .ok_or_else(|| RunnerError::Spawn("fake worker already spawned".to_owned()))?;
        match scenario {
            Scenario::Scripted(events) => Ok(SpawnedJob::new(
                Box::new(ScriptedFakeJob { events }),
                Arc::new(InertControl::default()),
            )),
            Scenario::Cancellable => {
                let control = Arc::new(CancellableControl::default());
                Ok(SpawnedJob::new(
                    Box::new(CancellableFakeJob {
                        control: control.clone(),
                        summary_sent: false,
                        exited: false,
                    }),
                    control,
                ))
            }
        }
    }
}

struct ScriptedFakeJob {
    events: VecDeque<RunnerEvent>,
}

impl RunningJob for ScriptedFakeJob {
    fn next_event(&mut self) -> Option<RunnerEvent> {
        self.events.pop_front()
    }
}

#[derive(Default)]
struct InertControl {
    cancelled: AtomicBool,
}

impl JobControl for InertControl {
    fn cancel(&self) -> Result<bool, RunnerError> {
        Ok(!self.cancelled.swap(true, Ordering::SeqCst))
    }
}

struct CancellableFakeJob {
    control: Arc<CancellableControl>,
    summary_sent: bool,
    exited: bool,
}

impl RunningJob for CancellableFakeJob {
    fn next_event(&mut self) -> Option<RunnerEvent> {
        if self.exited {
            return None;
        }
        if self.summary_sent {
            self.exited = true;
            return Some(RunnerEvent::Exited(137));
        }
        let mut cancelled = self.control.cancelled.lock().expect("fake worker lock");
        while !*cancelled {
            cancelled = self.control.wake.wait(cancelled).expect("fake worker wait");
        }
        self.summary_sent = true;
        Some(stdout(serde_json::json!({
            "schemaVersion": 1,
            "event": "summary",
            "outcome": "cancelled",
            "counts": {}
        })))
    }
}

#[derive(Default)]
struct CancellableControl {
    cancelled: Mutex<bool>,
    wake: Condvar,
    requested: AtomicBool,
}

impl JobControl for CancellableControl {
    fn cancel(&self) -> Result<bool, RunnerError> {
        if self.requested.swap(true, Ordering::SeqCst) {
            return Ok(false);
        }
        *self
            .cancelled
            .lock()
            .map_err(|_| RunnerError::Cancel("fake worker lock poisoned".to_owned()))? = true;
        self.wake.notify_all();
        Ok(true)
    }
}

fn stdout(value: serde_json::Value) -> RunnerEvent {
    RunnerEvent::Stdout(value.to_string())
}

fn artifact_event(kind: &str, path: PathBuf) -> RunnerEvent {
    stdout(serde_json::json!({
        "schemaVersion": 1,
        "event": "artifact",
        "kind": kind,
        "path": path
    }))
}
