pub mod args;

use crate::commands::args::{
    build_low_cost_args, build_no_tokens_args, build_retry_args, build_scan_args,
    build_translation_args, LowCostRequest, NoTokensRequest, RetryRequest, ScanBuildOptions,
    TranslationBuildOptions,
};
use crate::contracts::{ContractError, JobEvent, Operation, ScanRequest, TranslationRequest};
use crate::jobs::supervisor::{JobEventSink, JobId, JobSupervisor, SupervisorError};
use crate::paths::AppPaths;
use std::path::Path;
use thiserror::Error;

#[derive(Debug, Error, PartialEq, Eq)]
pub enum CommandError {
    #[error("invalid request: {0}")]
    Request(#[from] ContractError),
    #[error("job could not start: {0}")]
    Job(#[from] SupervisorError),
    #[error("a required command path is empty")]
    EmptyPath,
}

pub fn start_scan_job<S: JobEventSink>(
    supervisor: &JobSupervisor,
    request: ScanRequest,
    sink: S,
) -> Result<JobId, CommandError> {
    request.validate()?;
    Ok(supervisor.start(
        Operation::Scan,
        build_scan_args(&request, &ScanBuildOptions::default()),
        sink,
    )?)
}

/// Translation always validates the report and output directory against the managed project root
/// before the runner is asked to create a child process.
pub fn start_translation_for_project<S: JobEventSink>(
    supervisor: &JobSupervisor,
    project_dir: &Path,
    request: TranslationRequest,
    sink: S,
) -> Result<JobId, CommandError> {
    if request.mode != Operation::Translate {
        return Err(CommandError::Request(ContractError::InvalidTranslationMode));
    }
    request.validate_in_project(project_dir)?;
    Ok(supervisor.start(
        Operation::Translate,
        build_translation_args(&request, &TranslationBuildOptions::default()),
        sink,
    )?)
}

pub fn start_retry_job<S: JobEventSink>(
    supervisor: &JobSupervisor,
    request: RetryRequest,
    sink: S,
) -> Result<JobId, CommandError> {
    validate_non_empty_paths(&[&request.scan_jsonl, &request.output_dir])?;
    Ok(supervisor.start(Operation::Retry, build_retry_args(&request), sink)?)
}

pub fn start_no_tokens_job<S: JobEventSink>(
    supervisor: &JobSupervisor,
    request: NoTokensRequest,
    sink: S,
) -> Result<JobId, CommandError> {
    validate_non_empty_paths(&[&request.scan_jsonl, &request.output_dir])?;
    Ok(supervisor.start(Operation::NoTokens, build_no_tokens_args(&request), sink)?)
}

pub fn start_low_cost_job<S: JobEventSink>(
    supervisor: &JobSupervisor,
    request: LowCostRequest,
    sink: S,
) -> Result<JobId, CommandError> {
    validate_non_empty_paths(&[&request.scan_jsonl, &request.output_dir])?;
    Ok(supervisor.start(Operation::LowCost, build_low_cost_args(&request), sink)?)
}

#[tauri::command]
pub fn start_scan(
    supervisor: tauri::State<'_, JobSupervisor>,
    request: ScanRequest,
    channel: tauri::ipc::Channel<JobEvent>,
) -> Result<JobId, String> {
    start_scan_job(supervisor.inner(), request, channel).map_err(|error| error.to_string())
}

#[tauri::command]
pub fn start_translation(
    app_handle: tauri::AppHandle,
    supervisor: tauri::State<'_, JobSupervisor>,
    request: TranslationRequest,
    channel: tauri::ipc::Channel<JobEvent>,
) -> Result<JobId, String> {
    let paths = AppPaths::resolve(&app_handle).map_err(|error| error.to_string())?;
    start_translation_for_project(supervisor.inner(), &paths.projects_dir, request, channel)
        .map_err(|error| error.to_string())
}

#[tauri::command]
pub fn start_retry(
    supervisor: tauri::State<'_, JobSupervisor>,
    request: RetryRequest,
    channel: tauri::ipc::Channel<JobEvent>,
) -> Result<JobId, String> {
    start_retry_job(supervisor.inner(), request, channel).map_err(|error| error.to_string())
}

#[tauri::command]
pub fn start_no_tokens(
    supervisor: tauri::State<'_, JobSupervisor>,
    request: NoTokensRequest,
    channel: tauri::ipc::Channel<JobEvent>,
) -> Result<JobId, String> {
    start_no_tokens_job(supervisor.inner(), request, channel).map_err(|error| error.to_string())
}

#[tauri::command]
pub fn start_low_cost(
    supervisor: tauri::State<'_, JobSupervisor>,
    request: LowCostRequest,
    channel: tauri::ipc::Channel<JobEvent>,
) -> Result<JobId, String> {
    start_low_cost_job(supervisor.inner(), request, channel).map_err(|error| error.to_string())
}

#[tauri::command]
pub fn cancel_job(
    supervisor: tauri::State<'_, JobSupervisor>,
    job_id: String,
) -> crate::jobs::supervisor::CancelResult {
    supervisor.cancel(&JobId::from(job_id.as_str()))
}

fn validate_non_empty_paths(paths: &[&Path]) -> Result<(), CommandError> {
    if paths.iter().any(|path| path.as_os_str().is_empty()) {
        Err(CommandError::EmptyPath)
    } else {
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::{start_translation_for_project, CommandError};
    use crate::commands::args::SidecarCommand;
    use crate::contracts::{ContractError, Operation, TranslationRequest};
    use crate::jobs::runner::{JobRunner, RunnerError, SpawnedJob};
    use crate::jobs::supervisor::JobSupervisor;
    use std::path::PathBuf;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::sync::{mpsc, Arc};

    #[test]
    fn translation_start_validates_the_request_in_the_managed_project_before_spawning() {
        let runner = CountingRunner::default();
        let starts = runner.starts.clone();
        let supervisor = JobSupervisor::new(Arc::new(runner));
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..");
        let request = TranslationRequest {
            scan_jsonl: root.join("translation_reference/tests/fixtures/report/sample_scan.jsonl"),
            output_dir: root.join("desktop"),
            mode: Operation::Translate,
            chunk_size: 1,
        };
        let (sender, _receiver) = mpsc::channel();

        let result = start_translation_for_project(
            &supervisor,
            &root.join("desktop/src-tauri"),
            request,
            sender,
        );

        assert_eq!(
            result,
            Err(CommandError::Request(ContractError::OutsideProject))
        );
        assert_eq!(starts.load(Ordering::SeqCst), 0);
    }

    #[derive(Clone, Default)]
    struct CountingRunner {
        starts: Arc<AtomicUsize>,
    }

    impl JobRunner for CountingRunner {
        fn spawn(&self, _command: SidecarCommand) -> Result<SpawnedJob, RunnerError> {
            self.starts.fetch_add(1, Ordering::SeqCst);
            Err(RunnerError::Spawn("must not run".into()))
        }
    }
}
