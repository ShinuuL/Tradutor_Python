#[path = "support/fake_worker.rs"]
mod fake_worker;

use fake_worker::DeterministicFakeWorker;
use std::collections::BTreeMap;
use std::ffi::OsString;
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{mpsc, Arc};
use std::time::Duration;
use tradutordgames_desktop_lib::commands::args::{SidecarCommand, SidecarProgram};
use tradutordgames_desktop_lib::contracts::{JobEvent, JobOutcome, LogLevel, Operation};
use tradutordgames_desktop_lib::jobs::supervisor::{
    ArtifactValidator, CancelResult, JobSupervisor,
};

static NEXT_FIXTURE: AtomicU64 = AtomicU64::new(1);

#[test]
fn fake_worker_streams_every_v1_channel_and_malformed_stdout() {
    let fixture = ProjectFixture::new("full-stream");
    let artifact = fixture.write_project_file("reports/scan.jsonl", "{}\n");
    let supervisor = JobSupervisor::new(Arc::new(DeterministicFakeWorker::successful_scan(
        artifact.clone(),
    )));
    let (sender, receiver) = mpsc::channel();

    supervisor
        .start(
            Operation::Scan,
            command(&["scanJsonl"]),
            ArtifactValidator::from_project_root(&fixture.project).expect("project validator"),
            sender,
        )
        .expect("start fake worker");

    let events = collect_until_finished(&receiver);
    assert_eq!(events.len(), 8);
    assert!(matches!(
        &events[0],
        JobEvent::Started {
            operation: Operation::Scan,
            ..
        }
    ));
    assert!(matches!(
        &events[1],
        JobEvent::Progress {
            completed: 1,
            total: 2,
            ..
        }
    ));
    assert!(matches!(
        &events[2],
        JobEvent::Log {
            message,
            level: LogLevel::Info,
            ..
        } if message == "fixture log"
    ));
    assert!(matches!(
        &events[3],
        JobEvent::Log {
            message,
            level: LogLevel::Error,
            ..
        } if message == "fixture stderr"
    ));
    assert!(matches!(
        &events[4],
        JobEvent::Artifact {
            kind,
            path,
            ..
        } if kind == "scanJsonl" && path == &artifact
    ));
    assert!(matches!(
        &events[5],
        JobEvent::Log {
            message,
            level: LogLevel::Info,
            ..
        } if message == "{malformed-json"
    ));
    assert!(matches!(
        &events[6],
        JobEvent::Summary {
            outcome: JobOutcome::Succeeded,
            counts,
            ..
        } if counts == &BTreeMap::from([("entries".to_owned(), 1)])
    ));
    assert!(matches!(
        &events[7],
        JobEvent::Finished {
            outcome: JobOutcome::Succeeded,
            exit_code: 0,
            ..
        }
    ));
    assert!(events
        .iter()
        .all(|event| event.job_id() == events[0].job_id()));
}

#[test]
fn fake_worker_rejects_out_of_scope_artifacts() {
    let fixture = ProjectFixture::new("artifact-scope");
    let outside = fixture.write_outside_file("outside.jsonl", "{}\n");
    let supervisor =
        JobSupervisor::new(Arc::new(DeterministicFakeWorker::successful_scan(outside)));
    let (sender, receiver) = mpsc::channel();

    supervisor
        .start(
            Operation::Scan,
            command(&["scanJsonl"]),
            ArtifactValidator::from_project_root(&fixture.project).expect("project validator"),
            sender,
        )
        .expect("start fake worker");

    let events = collect_until_finished(&receiver);
    assert!(!events
        .iter()
        .any(|event| matches!(event, JobEvent::Artifact { .. })));
    assert!(events.iter().any(|event| matches!(
        event,
        JobEvent::Log {
            level: LogLevel::Warning,
            message,
            ..
        } if message.contains("artifact path")
    )));
    assert!(matches!(
        events.last(),
        Some(JobEvent::Finished {
            outcome: JobOutcome::Failed,
            exit_code: 0,
            ..
        })
    ));
}

#[test]
fn fake_worker_maps_needs_review_failed_and_cancelled_outcomes() {
    let needs_review_fixture = ProjectFixture::new("needs-review");
    let csv = needs_review_fixture.write_project_file("reports/no_tokens.csv", "item_id\n");
    let report = needs_review_fixture.write_project_file("reports/pending.md", "# Pending\n");
    let needs_review = run_to_completion(
        Operation::NoTokens,
        &["noTokensCsv", "pendingReport"],
        &needs_review_fixture.project,
        DeterministicFakeWorker::needs_review(csv, report),
    );
    assert!(matches!(
        needs_review.last(),
        Some(JobEvent::Finished {
            outcome: JobOutcome::NeedsReview,
            exit_code: 1,
            ..
        })
    ));

    let failed_fixture = ProjectFixture::new("failed");
    let failed = run_to_completion(
        Operation::Translate,
        &[],
        &failed_fixture.project,
        DeterministicFakeWorker::failed(17),
    );
    assert!(failed.iter().any(|event| matches!(
        event,
        JobEvent::Error {
            message,
            exit_code: 17,
            ..
        } if message == "fixture failure"
    )));
    assert!(matches!(
        failed.last(),
        Some(JobEvent::Finished {
            outcome: JobOutcome::Failed,
            exit_code: 17,
            ..
        })
    ));

    let cancelled_fixture = ProjectFixture::new("cancelled");
    let supervisor = JobSupervisor::new(Arc::new(DeterministicFakeWorker::cancellable()));
    let (sender, receiver) = mpsc::channel();
    let job_id = supervisor
        .start(
            Operation::Translate,
            command(&[]),
            ArtifactValidator::from_project_root(&cancelled_fixture.project)
                .expect("project validator"),
            sender,
        )
        .expect("start cancellable worker");
    assert!(matches!(
        receiver.recv_timeout(Duration::from_secs(2)),
        Ok(JobEvent::Started { .. })
    ));
    assert_eq!(supervisor.cancel(&job_id), CancelResult::Cancelled);
    let events = collect_until_finished(&receiver);
    assert!(matches!(
        events.last(),
        Some(JobEvent::Finished {
            outcome: JobOutcome::Cancelled,
            exit_code: 137,
            ..
        })
    ));
}

fn run_to_completion(
    operation: Operation,
    required_artifacts: &[&'static str],
    project: &Path,
    worker: DeterministicFakeWorker,
) -> Vec<JobEvent> {
    let supervisor = JobSupervisor::new(Arc::new(worker));
    let (sender, receiver) = mpsc::channel();
    supervisor
        .start(
            operation,
            command(required_artifacts),
            ArtifactValidator::from_project_root(project).expect("project validator"),
            sender,
        )
        .expect("start fake worker");
    collect_until_finished(&receiver)
}

fn command(required_artifact_kinds: &[&'static str]) -> SidecarCommand {
    SidecarCommand {
        program: SidecarProgram::Translator,
        args: vec![OsString::from("--events-jsonl")],
        required_artifact_kinds: required_artifact_kinds.to_vec(),
    }
}

fn collect_until_finished(receiver: &mpsc::Receiver<JobEvent>) -> Vec<JobEvent> {
    let mut events = Vec::new();
    while let Ok(event) = receiver.recv_timeout(Duration::from_secs(2)) {
        let finished = matches!(event, JobEvent::Finished { .. });
        events.push(event);
        if finished {
            break;
        }
    }
    assert!(matches!(events.last(), Some(JobEvent::Finished { .. })));
    events
}

struct ProjectFixture {
    root: PathBuf,
    project: PathBuf,
}

impl ProjectFixture {
    fn new(label: &str) -> Self {
        let id = NEXT_FIXTURE.fetch_add(1, Ordering::Relaxed);
        let root = std::env::temp_dir().join(format!(
            "tradutordgames-task11-worker-{label}-{}-{id}",
            std::process::id()
        ));
        let project = root.join("managed-project");
        fs::create_dir_all(&project).expect("create managed project fixture");
        Self { root, project }
    }

    fn write_project_file(&self, relative: &str, contents: &str) -> PathBuf {
        let path = self.project.join(relative);
        fs::create_dir_all(path.parent().expect("file parent")).expect("create fixture parent");
        fs::write(&path, contents).expect("write project fixture");
        path
    }

    fn write_outside_file(&self, relative: &str, contents: &str) -> PathBuf {
        let path = self.root.join("outside").join(relative);
        fs::create_dir_all(path.parent().expect("file parent")).expect("create outside parent");
        fs::write(&path, contents).expect("write outside fixture");
        path
    }
}

impl Drop for ProjectFixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.root);
    }
}
