pub mod args;

use crate::commands::args::{
    build_apply_args, build_detect_adapter_args, build_discover_models_args, build_low_cost_args,
    build_no_tokens_args, build_reapply_args, build_restore_args, build_retry_args, build_scan_args,
    build_translation_args, with_managed_translation_memory, LowCostRequest, NoTokensRequest,
    ReapplyRequest, RetryRequest, ScanBuildOptions, TranslationBuildOptions,
};
use crate::confirmation::{ApplySummary, ConfirmationError};
use crate::contracts::{
    validate_adapter_root, AdapterDetection, ApplyConfirmationRequest, ContractError,
    EngineDiscovery, ImportTranslationMemoryRequest, JobEvent, ManagedJobStart, Operation,
    PrepareApplyRequest, PrepareRestoreRequest, ReapplyReportRequest, RestoreConfirmationRequest,
    RetrySelectionRequest,
    SafeCommandError, ScanRequest, TranslationRequest,
};
use crate::jobs::supervisor::{
    ArtifactValidator, JobEventSink, JobId, JobSupervisor, SupervisorError,
};
use crate::paths::AppPaths;
use crate::persistence::{PersistenceStore, PersistingJobEventSink};
use crate::reports::{
    import_translation_memory, resolve_project, ApplyAuthorization, ApprovedActionError,
    ArtifactPreview, ExistingTranslationLink, ExistingTranslationLinkRequest, ReportError, ReportState,
    RestoreSummary, ReviewPage, ReviewRequest, REVIEW_REPORT_NAME,
};
use std::path::{Component, Path, PathBuf};
use std::sync::{Arc, Mutex};
use tauri::Manager;
use tauri_plugin_shell::ShellExt;
use thiserror::Error;

const DEFAULT_RETRY_CHUNK_SIZE: u8 = 10;

fn safe_command_error(message: &str) -> SafeCommandError {
    SafeCommandError {
        message: message.into(),
        validation_issue: None,
    }
}

fn apply_restore_start_error(error: CommandError, fallback: &str) -> SafeCommandError {
    match error {
        CommandError::Job(SupervisorError::SafePreflight(error)) => error,
        _ => safe_command_error(fallback),
    }
}

fn apply_restore_preflight_error(error: ApprovedActionError) -> SupervisorError {
    match error {
        ApprovedActionError::Confirmation(error) => SupervisorError::Preflight(error.to_string()),
        ApprovedActionError::Validation(issue) => {
            SupervisorError::SafePreflight(SafeCommandError {
                message: "A autorização não foi concluída.".into(),
                validation_issue: Some(issue),
            })
        }
    }
}

fn persisted_sink<S: JobEventSink>(
    app_handle: &tauri::AppHandle,
    downstream: S,
) -> PersistingJobEventSink<S> {
    let store = app_handle
        .state::<Arc<Mutex<PersistenceStore>>>()
        .inner()
        .clone();
    PersistingJobEventSink::new(store, downstream)
}

fn persisted_sink_for_project<S: JobEventSink>(
    app_handle: &tauri::AppHandle,
    project_dir: &Path,
    downstream: S,
) -> Result<PersistingJobEventSink<S>, String> {
    let store = app_handle
        .state::<Arc<Mutex<PersistenceStore>>>()
        .inner()
        .clone();
    PersistingJobEventSink::new_for_project(store, project_dir, downstream)
        .map_err(|error| error.to_string())
}

#[derive(Debug, Error, PartialEq, Eq)]
pub enum CommandError {
    #[error("invalid request: {0}")]
    Request(#[from] ContractError),
    #[error("job could not start: {0}")]
    Job(#[from] SupervisorError),
    #[error("a required command path is empty")]
    EmptyPath,
    #[error("low-cost threshold must be at least 1")]
    InvalidLowCostThreshold,
    #[error("engine name is required")]
    EmptyEngineName,
    #[error("adapter detection sidecar failed: {0}")]
    AdapterDetectionSidecar(String),
    #[error("adapter detection sidecar returned invalid JSON")]
    InvalidAdapterDetectionOutput,
    #[error("model discovery sidecar failed: {0}")]
    EngineDiscoverySidecar(String),
    #[error("model discovery sidecar returned invalid JSON")]
    InvalidEngineDiscoveryOutput,
    #[error("engine URL must be an http(s) address without whitespace")]
    InvalidEngineUrl,
    #[error("report request could not be completed: {0}")]
    Report(#[from] ReportError),
    #[error("apply confirmation is invalid: {0}")]
    Confirmation(#[from] ConfirmationError),
    #[error("the output directory already holds a translation report")]
    ReportWouldBeOverwritten,
}

fn managed_project_for_path(
    projects_dir: &Path,
    managed_path: &Path,
) -> Result<PathBuf, CommandError> {
    let projects_dir = projects_dir
        .canonicalize()
        .map_err(|_| ContractError::OutsideProject)?;
    let existing = std::iter::successors(Some(managed_path), |candidate| candidate.parent())
        .find(|candidate| candidate.exists())
        .ok_or(ContractError::OutsideProject)?
        .canonicalize()
        .map_err(|_| ContractError::OutsideProject)?;
    let relative = existing
        .strip_prefix(&projects_dir)
        .map_err(|_| ContractError::OutsideProject)?;
    let project_component = relative
        .components()
        .next()
        .filter(|component| matches!(component, Component::Normal(_)))
        .ok_or(ContractError::OutsideProject)?;
    let project = projects_dir
        .join(project_component.as_os_str())
        .canonicalize()
        .map_err(|_| ContractError::OutsideProject)?;
    if !project.is_dir() {
        return Err(ContractError::OutsideProject.into());
    }
    Ok(project)
}

fn translation_project(
    projects_dir: &Path,
    scan_jsonl: &Path,
    output_dir: &Path,
    chunk_size: u8,
) -> Result<PathBuf, CommandError> {
    let project = managed_project_for_path(projects_dir, scan_jsonl)?;
    validate_translation_inputs(&project, scan_jsonl, output_dir, chunk_size)?;
    Ok(project)
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct AdapterDetectionSidecarOutput {
    pub exit_code: Option<i32>,
    pub stdout: Vec<u8>,
    pub stderr: Vec<u8>,
}

/// The only synchronous sidecar call exposed by this module. Its command is built from a
/// validated root and contains the fixed `--detect-adapter` mode only.
pub(crate) fn detect_adapter_from_sidecar<F>(
    root: &Path,
    execute: F,
) -> Result<AdapterDetection, CommandError>
where
    F: FnOnce(
        crate::commands::args::SidecarCommand,
    ) -> Result<AdapterDetectionSidecarOutput, CommandError>,
{
    validate_adapter_root(root)?;
    let output = execute(build_detect_adapter_args(root))?;
    if output.exit_code != Some(0) {
        let detail = String::from_utf8_lossy(&output.stderr).trim().to_owned();
        return Err(CommandError::AdapterDetectionSidecar(
            if detail.is_empty() {
                "exited without a success status".into()
            } else {
                detail
            },
        ));
    }
    let detection = serde_json::from_slice::<AdapterDetection>(&output.stdout)
        .map_err(|_| CommandError::InvalidAdapterDetectionOutput)?;
    detection.validate()?;
    Ok(detection)
}

pub fn start_scan_job<S: JobEventSink>(
    supervisor: &JobSupervisor,
    project_dir: &Path,
    mut request: ScanRequest,
    sink: S,
) -> Result<JobId, CommandError> {
    request.validate_in_project(project_dir)?;
    request.output_base = project_dir.join("scan");
    let artifacts = ArtifactValidator::from_project_root(project_dir)?;
    Ok(supervisor.start(
        Operation::Scan,
        build_scan_args(&request, &ScanBuildOptions::from(&request.scan_options)),
        artifacts,
        sink,
    )?)
}

/// Translation always validates the report and output directory against the managed project root
/// before the runner is asked to create a child process.
/// `write_csv_report` abre `translation_report.csv` com `"w"`: traduzir sobre
/// uma pasta que ja tem relatorio o substitui inteiro, sem merge. Só `retry`
/// e `reapply` chamam `merge_csv_after_retry`. Como a saida sugerida aponta
/// para a pasta do projeto, iniciar uma traducao por engano em cima de um
/// resultado pronto apagava traducoes e decisoes de revisao em silencio.
/// Reaplicar e repetir continuam livres: eles preservam o relatorio.
fn refuse_existing_report(output_dir: &Path) -> Result<(), CommandError> {
    if output_dir.join(REVIEW_REPORT_NAME).is_file() {
        return Err(CommandError::ReportWouldBeOverwritten);
    }
    Ok(())
}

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
    refuse_existing_report(&request.output_dir)?;
    let artifacts = ArtifactValidator::from_project_root(project_dir)?;
    Ok(supervisor.start(
        Operation::Translate,
        build_translation_args(&request, &TranslationBuildOptions::default()),
        artifacts,
        sink,
    )?)
}

pub fn start_retry_in_project<S: JobEventSink>(
    supervisor: &JobSupervisor,
    project_dir: &Path,
    request: RetryRequest,
    sink: S,
) -> Result<JobId, CommandError> {
    validate_translation_inputs(
        project_dir,
        &request.scan_jsonl,
        &request.output_dir,
        request.chunk_size,
    )?;
    let artifacts = ArtifactValidator::from_project_root(project_dir)?;
    Ok(supervisor.start(
        Operation::Retry,
        build_retry_args(&request),
        artifacts,
        sink,
    )?)
}

pub fn start_selected_retry_in_project<S: JobEventSink>(
    supervisor: &JobSupervisor,
    projects_dir: &Path,
    reports: &Mutex<ReportState>,
    request: RetrySelectionRequest,
    sink: S,
) -> Result<JobId, CommandError> {
    start_selected_retry_with_managed_memory(supervisor, projects_dir, reports, request, None, sink)
}

fn start_selected_retry_with_managed_memory<S: JobEventSink>(
    supervisor: &JobSupervisor,
    projects_dir: &Path,
    reports: &Mutex<ReportState>,
    request: RetrySelectionRequest,
    managed_memory: Option<(std::path::PathBuf, std::path::PathBuf)>,
    sink: S,
) -> Result<JobId, CommandError> {
    request.validate()?;
    let project_dir = resolve_project(projects_dir, &request.project_id)?;
    let artifacts = ArtifactValidator::from_project_root(&project_dir)?;
    supervisor
        .start_after_preflight(Operation::Retry, artifacts, sink, || {
            let resolved = reports
                .lock()
                .map_err(|_| SupervisorError::Preflight("report state is unavailable".into()))?
                .authorize_retry_selection(projects_dir, request)
                .map_err(|error| SupervisorError::Preflight(error.to_string()))?;
            if resolved.project_dir != project_dir {
                return Err(SupervisorError::Preflight(
                    "retry project association changed".into(),
                ));
            }
            let retry = RetryRequest {
                scan_jsonl: resolved.scan_jsonl,
                output_dir: resolved.output_dir,
                item_ids: resolved.item_ids,
                chunk_size: DEFAULT_RETRY_CHUNK_SIZE,
                force_engine: false,
                game_tm: None,
                global_tm: None,
                engine_url: None,
                engine_model: None,
            };
            validate_translation_inputs(
                &resolved.project_dir,
                &retry.scan_jsonl,
                &retry.output_dir,
                retry.chunk_size,
            )
            .map_err(|error| SupervisorError::Preflight(error.to_string()))?;
            let command = build_retry_args(&retry);
            Ok(match &managed_memory {
                Some((global_tm, sqlite_tm)) => {
                    with_managed_translation_memory(command, global_tm, sqlite_tm)
                }
                None => command,
            })
        })
        .map_err(CommandError::from)
}

fn start_reapply_report_in_project<S: JobEventSink>(
    supervisor: &JobSupervisor,
    projects_dir: &Path,
    reports: &Mutex<ReportState>,
    request: ReapplyReportRequest,
    sink: S,
) -> Result<JobId, CommandError> {
    request.validate()?;
    let project_dir = resolve_project(projects_dir, &request.project_id)?;
    let artifacts = ArtifactValidator::from_project_root(&project_dir)?;
    supervisor
        .start_after_preflight(Operation::Retry, artifacts, sink, || {
            let resolved = reports
                .lock()
                .map_err(|_| SupervisorError::Preflight("report state is unavailable".into()))?
                .authorize_reapply(projects_dir, request)
                .map_err(|error| SupervisorError::Preflight(error.to_string()))?;
            if resolved.project_dir != project_dir {
                return Err(SupervisorError::Preflight(
                    "reapply project association changed".into(),
                ));
            }
            validate_translation_inputs(
                &resolved.project_dir,
                &resolved.scan_jsonl,
                &resolved.output_dir,
                1,
            )
            .map_err(|error| SupervisorError::Preflight(error.to_string()))?;
            Ok(build_reapply_args(&ReapplyRequest {
                scan_jsonl: resolved.scan_jsonl,
                output_dir: resolved.output_dir,
            }))
        })
        .map_err(CommandError::from)
}

pub fn start_no_tokens_in_project<S: JobEventSink>(
    supervisor: &JobSupervisor,
    project_dir: &Path,
    request: NoTokensRequest,
    sink: S,
) -> Result<JobId, CommandError> {
    validate_translation_inputs(project_dir, &request.scan_jsonl, &request.output_dir, 1)?;
    if request.engine_name.trim().is_empty() {
        return Err(CommandError::EmptyEngineName);
    }
    refuse_existing_report(&request.output_dir)?;
    let artifacts = ArtifactValidator::from_project_root(project_dir)?;
    Ok(supervisor.start(
        Operation::NoTokens,
        build_no_tokens_args(&request),
        artifacts,
        sink,
    )?)
}

pub fn start_low_cost_in_project<S: JobEventSink>(
    supervisor: &JobSupervisor,
    project_dir: &Path,
    request: LowCostRequest,
    sink: S,
) -> Result<JobId, CommandError> {
    validate_translation_inputs(
        project_dir,
        &request.scan_jsonl,
        &request.output_dir,
        request.chunk_size,
    )?;
    if request.threshold == 0 {
        return Err(CommandError::InvalidLowCostThreshold);
    }
    refuse_existing_report(&request.output_dir)?;
    let artifacts = ArtifactValidator::from_project_root(project_dir)?;
    Ok(supervisor.start(
        Operation::LowCost,
        build_low_cost_args(&request),
        artifacts,
        sink,
    )?)
}

/// Consumes an apply authorization only after revalidating its sealed snapshot inside the
/// supervisor's pre-spawn admission section. No caller-controlled path can reach this command.
pub fn start_confirmed_apply<S: JobEventSink>(
    supervisor: &JobSupervisor,
    projects_dir: &Path,
    reports: &Mutex<ReportState>,
    authorization_token: &str,
    sink: S,
) -> Result<JobId, CommandError> {
    let artifacts = ArtifactValidator::from_project_root(projects_dir)?;
    supervisor
        .start_after_preflight(Operation::Apply, artifacts, sink, || {
            let confirmed = reports
                .lock()
                .map_err(|_| SupervisorError::Preflight("report state is unavailable".into()))?
                .consume_approved_apply_for_command(authorization_token)
                .map_err(apply_restore_preflight_error)?;
            Ok(build_apply_args(&confirmed))
        })
        .map_err(CommandError::from)
}

#[tauri::command]
pub fn start_scan(
    app_handle: tauri::AppHandle,
    supervisor: tauri::State<'_, JobSupervisor>,
    request: ScanRequest,
    channel: tauri::ipc::Channel<JobEvent>,
) -> Result<JobId, String> {
    let paths = AppPaths::resolve(&app_handle).map_err(|error| error.to_string())?;
    let project = managed_project_for_path(&paths.projects_dir, &request.output_base)
        .map_err(|error| error.to_string())?;
    let sink = persisted_sink_for_project(&app_handle, &project, channel)?;
    start_scan_job(supervisor.inner(), &project, request, sink).map_err(|error| error.to_string())
}

#[tauri::command]
pub fn detect_adapter(
    app_handle: tauri::AppHandle,
    root: std::path::PathBuf,
) -> Result<AdapterDetection, String> {
    detect_adapter_from_sidecar(&root, |command| {
        let sidecar = app_handle
            .shell()
            .sidecar(command.program.runtime_name())
            .map_err(|error| CommandError::AdapterDetectionSidecar(error.to_string()))?
            .args(command.args);
        let output = tauri::async_runtime::block_on(sidecar.output())
            .map_err(|error| CommandError::AdapterDetectionSidecar(error.to_string()))?;
        Ok(AdapterDetectionSidecarOutput {
            exit_code: output.status.code(),
            stdout: output.stdout,
            stderr: output.stderr,
        })
    })
    .map_err(|error| error.to_string())
}

/// The engine URL crosses into a sidecar argument list, so it is validated here rather
/// than trusted: only an http(s) address with no whitespace and no leading dash is
/// accepted, which keeps a crafted value from being read as another CLI switch.
pub(crate) fn validate_engine_url(engine_url: &str) -> Result<(), CommandError> {
    let trimmed = engine_url.trim();
    let looks_like_url = trimmed.starts_with("http://") || trimmed.starts_with("https://");
    if !looks_like_url || trimmed != engine_url || engine_url.chars().any(char::is_whitespace) {
        return Err(CommandError::InvalidEngineUrl);
    }
    Ok(())
}

pub(crate) fn discover_models_from_sidecar<F>(
    engine_url: Option<&str>,
    execute: F,
) -> Result<EngineDiscovery, CommandError>
where
    F: FnOnce(
        crate::commands::args::SidecarCommand,
    ) -> Result<AdapterDetectionSidecarOutput, CommandError>,
{
    if let Some(engine_url) = engine_url {
        validate_engine_url(engine_url)?;
    }
    let output = execute(build_discover_models_args(engine_url))?;
    if output.exit_code != Some(0) {
        let detail = String::from_utf8_lossy(&output.stderr).trim().to_owned();
        return Err(CommandError::EngineDiscoverySidecar(if detail.is_empty() {
            "exited without a success status".into()
        } else {
            detail
        }));
    }
    serde_json::from_slice::<EngineDiscovery>(&output.stdout)
        .map_err(|_| CommandError::InvalidEngineDiscoveryOutput)
}

/// Lists the models the local OpenAI-compatible server advertises, so the UI can offer a
/// picker instead of a free-text field where a typo becomes an HTTP 404 mid-batch.
#[tauri::command]
pub fn discover_models(
    app_handle: tauri::AppHandle,
    engine_url: Option<String>,
) -> Result<EngineDiscovery, String> {
    discover_models_from_sidecar(engine_url.as_deref(), |command| {
        let sidecar = app_handle
            .shell()
            .sidecar(command.program.runtime_name())
            .map_err(|error| CommandError::EngineDiscoverySidecar(error.to_string()))?
            .args(command.args);
        let output = tauri::async_runtime::block_on(sidecar.output())
            .map_err(|error| CommandError::EngineDiscoverySidecar(error.to_string()))?;
        Ok(AdapterDetectionSidecarOutput {
            exit_code: output.status.code(),
            stdout: output.stdout,
            stderr: output.stderr,
        })
    })
    .map_err(|error| error.to_string())
}

#[tauri::command]
pub fn start_translation(
    app_handle: tauri::AppHandle,
    supervisor: tauri::State<'_, JobSupervisor>,
    request: TranslationRequest,
    channel: tauri::ipc::Channel<JobEvent>,
) -> Result<ManagedJobStart, String> {
    let paths = AppPaths::resolve(&app_handle).map_err(|error| error.to_string())?;
    let project = translation_project(
        &paths.projects_dir,
        &request.scan_jsonl,
        &request.output_dir,
        request.chunk_size,
    )
    .map_err(|error| error.to_string())?;
    request
        .validate_in_project(&project)
        .map_err(|error| error.to_string())?;
    let artifacts =
        ArtifactValidator::from_project_root(&project).map_err(|error| error.to_string())?;
    if let Some(engine_url) = request.engine_url.as_deref() {
        validate_engine_url(engine_url).map_err(|error| error.to_string())?;
    }
    let command = with_managed_translation_memory(
        build_translation_args(
            &request,
            &TranslationBuildOptions {
                engine_url: request.engine_url.clone(),
                engine_model: request.engine_model.clone(),
                ..TranslationBuildOptions::default()
            },
        ),
        &paths.global_tm_path(),
        &paths.sqlite_tm_path(),
    );
    let sink = TranslationArtifactSink {
        app_handle: app_handle.clone(),
        channel,
        projects_dir: paths.projects_dir.clone(),
        registration: TranslationArtifactRegistration::ManagedOutput {
            scan_jsonl: request.scan_jsonl.clone(),
            output_dir: request.output_dir.clone(),
        },
    };
    let project_id = project
        .file_name()
        .map(|value| value.to_string_lossy().into_owned())
        .ok_or_else(|| ContractError::OutsideProject.to_string())?;

    supervisor
        .start(
            Operation::Translate,
            command,
            artifacts,
            persisted_sink_for_project(&app_handle, &project, sink)?,
        )
        .map(|job_id| ManagedJobStart {
            job_id: job_id.as_str().to_owned(),
            project_id: project_id.clone(),
        })
        .map_err(|error| error.to_string())
}

#[tauri::command]
pub fn start_retry(
    app_handle: tauri::AppHandle,
    supervisor: tauri::State<'_, JobSupervisor>,
    request: RetryRequest,
    channel: tauri::ipc::Channel<JobEvent>,
) -> Result<JobId, String> {
    let paths = AppPaths::resolve(&app_handle).map_err(|error| error.to_string())?;
    let project = translation_project(
        &paths.projects_dir,
        &request.scan_jsonl,
        &request.output_dir,
        request.chunk_size,
    )
    .map_err(|error| error.to_string())?;
    let artifacts =
        ArtifactValidator::from_project_root(&project).map_err(|error| error.to_string())?;
    let command = with_managed_translation_memory(
        build_retry_args(&request),
        &paths.global_tm_path(),
        &paths.sqlite_tm_path(),
    );
    supervisor
        .start(
            Operation::Retry,
            command,
            artifacts,
            persisted_sink_for_project(&app_handle, &project, channel)?,
        )
        .map_err(|error| error.to_string())
}

#[tauri::command]
pub fn start_selected_retry(
    app_handle: tauri::AppHandle,
    supervisor: tauri::State<'_, JobSupervisor>,
    reports: tauri::State<'_, Mutex<ReportState>>,
    request: RetrySelectionRequest,
    channel: tauri::ipc::Channel<JobEvent>,
) -> Result<JobId, String> {
    let paths = AppPaths::resolve(&app_handle).map_err(|error| error.to_string())?;
    let project = resolve_project(&paths.projects_dir, &request.project_id)
        .map_err(|error| error.to_string())?;
    let sink = TranslationArtifactSink {
        app_handle: app_handle.clone(),
        channel,
        projects_dir: paths.projects_dir.clone(),
        registration: TranslationArtifactRegistration::RetrySource {
            report_artifact_id: request.report_artifact_id.clone(),
        },
    };
    start_selected_retry_with_managed_memory(
        supervisor.inner(),
        &paths.projects_dir,
        reports.inner(),
        request,
        Some((paths.global_tm_path(), paths.sqlite_tm_path())),
        persisted_sink_for_project(&app_handle, &project, sink)?,
    )
    .map_err(|error| error.to_string())
}

#[tauri::command]
pub fn start_reapply_report(
    app_handle: tauri::AppHandle,
    supervisor: tauri::State<'_, JobSupervisor>,
    reports: tauri::State<'_, Mutex<ReportState>>,
    request: ReapplyReportRequest,
    channel: tauri::ipc::Channel<JobEvent>,
) -> Result<JobId, String> {
    let paths = AppPaths::resolve(&app_handle).map_err(|error| error.to_string())?;
    let project = resolve_project(&paths.projects_dir, &request.project_id)
        .map_err(|error| error.to_string())?;
    let sink = TranslationArtifactSink {
        app_handle: app_handle.clone(),
        channel,
        projects_dir: paths.projects_dir.clone(),
        registration: TranslationArtifactRegistration::RetrySource {
            report_artifact_id: request.report_artifact_id.clone(),
        },
    };
    start_reapply_report_in_project(
        supervisor.inner(),
        &paths.projects_dir,
        reports.inner(),
        request,
        persisted_sink_for_project(&app_handle, &project, sink)?,
    )
    .map_err(|error| error.to_string())
}

#[tauri::command]
pub fn start_no_tokens(
    app_handle: tauri::AppHandle,
    supervisor: tauri::State<'_, JobSupervisor>,
    request: NoTokensRequest,
    channel: tauri::ipc::Channel<JobEvent>,
) -> Result<ManagedJobStart, String> {
    let paths = AppPaths::resolve(&app_handle).map_err(|error| error.to_string())?;
    let project = translation_project(
        &paths.projects_dir,
        &request.scan_jsonl,
        &request.output_dir,
        1,
    )
    .map_err(|error| error.to_string())?;
    if request.engine_name.trim().is_empty() {
        return Err(CommandError::EmptyEngineName.to_string());
    }
    let artifacts =
        ArtifactValidator::from_project_root(&project).map_err(|error| error.to_string())?;
    let command = with_managed_translation_memory(
        build_no_tokens_args(&request),
        &paths.global_tm_path(),
        &paths.sqlite_tm_path(),
    );
    let project_id = project
        .file_name()
        .map(|value| value.to_string_lossy().into_owned())
        .ok_or_else(|| ContractError::OutsideProject.to_string())?;
    supervisor
        .start(
            Operation::NoTokens,
            command,
            artifacts,
            persisted_sink_for_project(&app_handle, &project, channel)?,
        )
        .map(|job_id| ManagedJobStart {
            job_id: job_id.as_str().to_owned(),
            project_id: project_id.clone(),
        })
        .map_err(|error| error.to_string())
}

#[tauri::command]
pub fn start_low_cost(
    app_handle: tauri::AppHandle,
    supervisor: tauri::State<'_, JobSupervisor>,
    request: LowCostRequest,
    channel: tauri::ipc::Channel<JobEvent>,
) -> Result<ManagedJobStart, String> {
    let paths = AppPaths::resolve(&app_handle).map_err(|error| error.to_string())?;
    let project = translation_project(
        &paths.projects_dir,
        &request.scan_jsonl,
        &request.output_dir,
        request.chunk_size,
    )
    .map_err(|error| error.to_string())?;
    if request.threshold == 0 {
        return Err(CommandError::InvalidLowCostThreshold.to_string());
    }
    let artifacts =
        ArtifactValidator::from_project_root(&project).map_err(|error| error.to_string())?;
    let project_id = project
        .file_name()
        .map(|value| value.to_string_lossy().into_owned())
        .ok_or_else(|| ContractError::OutsideProject.to_string())?;

    let command = with_managed_translation_memory(
        build_low_cost_args(&request),
        &paths.global_tm_path(),
        &paths.sqlite_tm_path(),
    );
    supervisor
        .start(
            Operation::LowCost,
            command,
            artifacts,
            persisted_sink_for_project(&app_handle, &project, channel)?,
        )
        .map(|job_id| ManagedJobStart {
            job_id: job_id.as_str().to_owned(),
            project_id: project_id.clone(),
        })
        .map_err(|error| error.to_string())
}

#[tauri::command]
pub fn cancel_job(
    supervisor: tauri::State<'_, JobSupervisor>,
    job_id: String,
) -> crate::jobs::supervisor::CancelResult {
    supervisor.cancel(&JobId::from(job_id.as_str()))
}

#[tauri::command]
pub fn load_review(
    app_handle: tauri::AppHandle,
    reports: tauri::State<'_, Mutex<ReportState>>,
    request: ReviewRequest,
) -> Result<ReviewPage, String> {
    let paths = AppPaths::resolve(&app_handle).map_err(|error| error.to_string())?;
    reports
        .lock()
        .map_err(|_| "report state is unavailable".to_owned())?
        .load_review(&paths.projects_dir, request)
        .map_err(|error| error.to_string())
}

#[tauri::command]
pub fn link_existing_translation(
    app_handle: tauri::AppHandle,
    reports: tauri::State<'_, Mutex<ReportState>>,
    request: ExistingTranslationLinkRequest,
) -> Result<ExistingTranslationLink, String> {
    let paths = AppPaths::resolve(&app_handle).map_err(|error| error.to_string())?;
    reports
        .lock()
        .map_err(|_| "report state is unavailable".to_owned())?
        .link_existing_translated_directory(
            &paths.projects_dir,
            &request.translated_dir,
            request.scan_jsonl.as_deref(),
        )
        .map_err(|error| error.to_string())
}

#[tauri::command]
pub fn prepare_apply(
    app_handle: tauri::AppHandle,
    reports: tauri::State<'_, Mutex<ReportState>>,
    request: PrepareApplyRequest,
) -> Result<ApplySummary, SafeCommandError> {
    let paths = AppPaths::resolve(&app_handle)
        .map_err(|_| safe_command_error("Não foi possível gerar o resumo selado."))?;
    reports
        .lock()
        .map_err(|_| safe_command_error("Não foi possível gerar o resumo selado."))?
        .prepare_apply(&paths.projects_dir, request)
        .map_err(|_| safe_command_error("Não foi possível gerar o resumo selado."))
}

#[tauri::command]
pub fn confirm_apply(
    reports: tauri::State<'_, Mutex<ReportState>>,
    request: ApplyConfirmationRequest,
) -> Result<ApplyAuthorization, SafeCommandError> {
    reports
        .lock()
        .map_err(|_| safe_command_error("A autorização não foi concluída."))?
        .confirm_apply(&request.confirmation_token, &request.summary_hash)
        .map_err(|_| safe_command_error("A autorização não foi concluída."))
}

/// The frontend can submit only the opaque authorization emitted by `confirm_apply`.
/// It cannot provide paths or the game-write approval flag.
#[tauri::command]
pub fn apply_translation(
    app_handle: tauri::AppHandle,
    supervisor: tauri::State<'_, JobSupervisor>,
    reports: tauri::State<'_, Mutex<ReportState>>,
    authorization_token: String,
    channel: tauri::ipc::Channel<JobEvent>,
) -> Result<JobId, SafeCommandError> {
    let paths = AppPaths::resolve(&app_handle)
        .map_err(|_| safe_command_error("Não foi possível iniciar a aplicação da tradução."))?;
    let sink = persisted_sink(
        &app_handle,
        ApplyingSink {
            app_handle: app_handle.clone(),
            channel,
            projects_dir: paths.projects_dir.clone(),
            manifest_tracker: ManifestRegistrationTracker::default(),
        },
    );
    start_confirmed_apply(
        supervisor.inner(),
        &paths.projects_dir,
        reports.inner(),
        &authorization_token,
        sink,
    )
    .map_err(|error| {
        apply_restore_start_error(error, "Não foi possível iniciar a aplicação da tradução.")
    })
}

#[tauri::command]
pub fn prepare_restore(
    reports: tauri::State<'_, Mutex<ReportState>>,
    request: PrepareRestoreRequest,
) -> Result<RestoreSummary, SafeCommandError> {
    reports
        .lock()
        .map_err(|_| safe_command_error("O manifesto autorizado não pôde ser validado."))?
        .prepare_restore(request)
        .map_err(|_| safe_command_error("O manifesto autorizado não pôde ser validado."))
}

#[tauri::command]
pub fn confirm_restore(
    reports: tauri::State<'_, Mutex<ReportState>>,
    request: RestoreConfirmationRequest,
) -> Result<ApplyAuthorization, SafeCommandError> {
    reports
        .lock()
        .map_err(|_| safe_command_error("A autorização não foi concluída."))?
        .confirm_restore(&request.confirmation_token, &request.summary_hash)
        .map_err(|_| safe_command_error("A autorização não foi concluída."))
}

#[tauri::command]
pub fn restore_backup(
    app_handle: tauri::AppHandle,
    supervisor: tauri::State<'_, JobSupervisor>,
    reports: tauri::State<'_, Mutex<ReportState>>,
    authorization_token: String,
    channel: tauri::ipc::Channel<JobEvent>,
) -> Result<JobId, SafeCommandError> {
    let request = reports
        .lock()
        .map_err(|_| safe_command_error("A autorização não foi concluída."))?
        .consume_approved_restore_for_command(&authorization_token)
        .map_err(|error| match error {
            ApprovedActionError::Confirmation(_) => {
                safe_command_error("A autorização não foi concluída.")
            }
            ApprovedActionError::Validation(issue) => SafeCommandError {
                message: "A autorização não foi concluída.".into(),
                validation_issue: Some(issue),
            },
        })?;
    let paths = AppPaths::resolve(&app_handle)
        .map_err(|_| safe_command_error("Não foi possível iniciar a restauração do backup."))?;
    let artifacts = ArtifactValidator::from_project_root(&paths.projects_dir)
        .map_err(|_| safe_command_error("Não foi possível iniciar a restauração do backup."))?;
    let sink = persisted_sink(
        &app_handle,
        ApplyingSink {
            app_handle: app_handle.clone(),
            channel,
            projects_dir: paths.projects_dir.clone(),
            manifest_tracker: ManifestRegistrationTracker::default(),
        },
    );
    supervisor
        .start(
            Operation::Restore,
            build_restore_args(&request),
            artifacts,
            sink,
        )
        .map_err(|_| safe_command_error("Não foi possível iniciar a restauração do backup."))
}

#[tauri::command]
pub fn latest_manifest_artifact(
    reports: tauri::State<'_, Mutex<ReportState>>,
) -> Result<String, String> {
    reports
        .lock()
        .map_err(|_| "report state is unavailable".to_owned())?
        .latest_manifest_artifact_id()
        .map_err(|error| error.to_string())
}

#[tauri::command]
pub fn open_artifact(
    reports: tauri::State<'_, Mutex<ReportState>>,
    artifact_id: String,
) -> Result<(), String> {
    let path = reports
        .lock()
        .map_err(|_| "report state is unavailable".to_owned())?
        .open_artifact(&artifact_id)
        .map_err(|error| error.to_string())?;
    tauri_plugin_opener::open_path(path, None::<&str>).map_err(|error| error.to_string())
}

#[tauri::command]
pub fn preview_artifact(
    reports: tauri::State<'_, Mutex<ReportState>>,
    artifact_id: String,
) -> Result<ArtifactPreview, String> {
    reports
        .lock()
        .map_err(|_| "report state is unavailable".to_owned())?
        .preview_artifact(&artifact_id)
        .map_err(|error| error.to_string())
}

#[tauri::command]
pub fn import_tm(
    app_handle: tauri::AppHandle,
    request: ImportTranslationMemoryRequest,
) -> Result<crate::reports::ImportTranslationMemoryResult, String> {
    let paths = AppPaths::resolve(&app_handle).map_err(|error| error.to_string())?;
    import_translation_memory(&paths.tm_dir, &request.source).map_err(|error| error.to_string())
}

#[derive(Clone)]
struct ApplyingSink {
    app_handle: tauri::AppHandle,
    channel: tauri::ipc::Channel<JobEvent>,
    projects_dir: std::path::PathBuf,
    manifest_tracker: ManifestRegistrationTracker,
}

#[derive(Clone)]
struct TranslationArtifactSink {
    app_handle: tauri::AppHandle,
    channel: tauri::ipc::Channel<JobEvent>,
    projects_dir: std::path::PathBuf,
    registration: TranslationArtifactRegistration,
}

#[derive(Clone)]
enum TranslationArtifactRegistration {
    ManagedOutput {
        scan_jsonl: std::path::PathBuf,
        output_dir: std::path::PathBuf,
    },
    RetrySource {
        report_artifact_id: String,
    },
}

#[derive(Debug, Clone, Default)]
struct ManifestRegistrationTracker {
    tracked: Arc<Mutex<Option<TrackedManifest>>>,
}

#[derive(Debug, Clone)]
struct TrackedManifest {
    kind: String,
    path: PathBuf,
    artifact_id: String,
}

impl ManifestRegistrationTracker {
    fn record(
        &self,
        reports: &mut ReportState,
        projects_dir: &Path,
        kind: &str,
        path: &Path,
    ) -> Result<Option<String>, ReportError> {
        if kind != "appliedManifest" && kind != "restoreManifest" {
            return Ok(None);
        }
        let artifact_id = reports.register_applied_manifest(projects_dir, path)?;
        *self.tracked.lock().expect("manifest tracker lock poisoned") = Some(TrackedManifest {
            kind: kind.into(),
            path: path.to_owned(),
            artifact_id: artifact_id.clone(),
        });
        Ok(Some(artifact_id))
    }

    fn refresh_after_finish(
        &self,
        reports: &mut ReportState,
        projects_dir: &Path,
    ) -> Result<Option<String>, ReportError> {
        let tracked = self
            .tracked
            .lock()
            .expect("manifest tracker lock poisoned")
            .clone();
        let Some(tracked) = tracked else {
            return Ok(None);
        };
        if tracked.kind != "restoreManifest" {
            return Ok(Some(tracked.artifact_id));
        }
        let artifact_id = reports.register_applied_manifest(projects_dir, &tracked.path)?;
        *self.tracked.lock().expect("manifest tracker lock poisoned") = Some(TrackedManifest {
            artifact_id: artifact_id.clone(),
            ..tracked
        });
        Ok(Some(artifact_id))
    }
}

fn register_translation_csv_artifact(
    reports: &mut ReportState,
    projects_dir: &Path,
    registration: &TranslationArtifactRegistration,
    path: &Path,
) -> Result<String, ReportError> {
    match registration {
        TranslationArtifactRegistration::ManagedOutput {
            scan_jsonl,
            output_dir,
        } => reports.register_retry_association(projects_dir, scan_jsonl, output_dir, path),
        TranslationArtifactRegistration::RetrySource { report_artifact_id } => {
            reports.register_retry_report_from_source(report_artifact_id, path)
        }
    }
}

impl JobEventSink for TranslationArtifactSink {
    fn send(&self, event: JobEvent) {
        if let JobEvent::Artifact { job_id, kind, path } = &event {
            if kind == "translationCsv" {
                let reports = self.app_handle.state::<Mutex<ReportState>>();
                let registered = reports.lock().ok().and_then(|mut reports| {
                    register_translation_csv_artifact(
                        &mut reports,
                        &self.projects_dir,
                        &self.registration,
                        path,
                    )
                    .ok()
                });
                if registered.is_none() {
                    let _ = self.channel.send(JobEvent::Log {
                        job_id: job_id.clone(),
                        message: "O relatório foi produzido, mas sua associação segura para retry não pôde ser registrada.".into(),
                        level: crate::contracts::LogLevel::Warning,
                    });
                }
            }
        }
        let _ = self.channel.send(event);
    }
}

impl JobEventSink for ApplyingSink {
    fn send(&self, event: JobEvent) {
        if let JobEvent::Artifact { job_id, kind, path } = &event {
            if kind == "appliedManifest" || kind == "restoreManifest" {
                let reports_state = self.app_handle.state::<Mutex<ReportState>>();
                let lock = reports_state.lock();
                if let Ok(mut reports) = lock {
                    if self
                        .manifest_tracker
                        .record(&mut reports, &self.projects_dir, kind, path)
                        .is_err()
                    {
                        let _ = self.channel.send(JobEvent::Log {
                            job_id: job_id.clone(),
                            message: "O manifesto foi produzido, mas seu registro seguro não pôde ser atualizado.".into(),
                            level: crate::contracts::LogLevel::Warning,
                        });
                    }
                };
            }
        }
        if let JobEvent::Finished { job_id, .. } = &event {
            let reports_state = self.app_handle.state::<Mutex<ReportState>>();
            let lock = reports_state.lock();
            if let Ok(mut reports) = lock {
                if self
                    .manifest_tracker
                    .refresh_after_finish(&mut reports, &self.projects_dir)
                    .is_err()
                {
                    let _ = self.channel.send(JobEvent::Log {
                        job_id: job_id.clone(),
                        message: "O manifesto foi preservado, mas seu hash final não pôde ser registrado.".into(),
                        level: crate::contracts::LogLevel::Warning,
                    });
                }
            };
        }
        let _ = self.channel.send(event);
    }
}

fn validate_translation_inputs(
    project_dir: &Path,
    scan_jsonl: &Path,
    output_dir: &Path,
    chunk_size: u8,
) -> Result<(), CommandError> {
    TranslationRequest {
        scan_jsonl: scan_jsonl.to_owned(),
        output_dir: output_dir.to_owned(),
        mode: Operation::Translate,
        chunk_size,
        engine_url: None,
        engine_model: None,
    }
    .validate_in_project(project_dir)
    .map_err(CommandError::from)
}

#[cfg(test)]
mod tests {
    use super::{
        detect_adapter_from_sidecar, discover_models_from_sidecar,
        register_translation_csv_artifact, start_confirmed_apply, start_low_cost_in_project,
        start_no_tokens_in_project, start_retry_in_project, start_scan_job,
        start_selected_retry_in_project, start_translation_for_project, translation_project,
        validate_engine_url, AdapterDetectionSidecarOutput, CommandError,
        ManifestRegistrationTracker, TranslationArtifactRegistration, REVIEW_REPORT_NAME,
    };
    use crate::commands::args::{LowCostRequest, NoTokensRequest, RetryRequest, SidecarCommand};
    use crate::contracts::{
        ContractError, Operation, PrepareApplyRequest, PrepareRestoreRequest,
        RetrySelectionRequest, ScanOptions, ScanRequest, TranslationRequest,
    };
    use crate::jobs::runner::{
        JobControl, JobRunner, RunnerError, RunnerEvent, RunningJob, SpawnedJob,
    };
    use crate::jobs::supervisor::{JobEventSink, JobSupervisor, SupervisorError};
    use crate::reports::{ReportState, ReviewRequest, ReviewSort, SortDirection};
    use sha2::Digest;
    use std::fs;
    use std::path::{Path, PathBuf};
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::sync::{mpsc, Arc, Mutex};

    #[test]
    fn model_discovery_executes_only_the_declared_read_only_sidecar_command() {
        let result = discover_models_from_sidecar(None, |command| {
            assert_eq!(command.program.runtime_name(), "translate_game_text");
            assert_eq!(command.args, vec![std::ffi::OsString::from("discover-models")]);
            assert!(command.required_artifact_kinds.is_empty());
            Ok(AdapterDetectionSidecarOutput {
                exit_code: Some(0),
                stdout: br#"{"servers":[{"baseUrl":"http://localhost:11434/v1","label":"Ollama","models":["qwen2.5:7b-instruct"],"reachable":true,"error":null}],"defaultBaseUrl":"http://localhost:11434/v1","defaultModel":"qwen2.5:7b-instruct"}"#.to_vec(),
                stderr: Vec::new(),
            })
        })
        .expect("parse model discovery");

        assert_eq!(result.default_model.as_deref(), Some("qwen2.5:7b-instruct"));
        assert_eq!(result.servers[0].models, vec!["qwen2.5:7b-instruct"]);
    }

    #[test]
    fn model_discovery_reports_an_unreachable_server_as_data_not_as_a_failure() {
        let result = discover_models_from_sidecar(Some("http://localhost:9999/v1"), |command| {
            assert_eq!(
                command.args,
                vec![
                    std::ffi::OsString::from("discover-models"),
                    std::ffi::OsString::from("--engine-url"),
                    std::ffi::OsString::from("http://localhost:9999/v1"),
                ]
            );
            Ok(AdapterDetectionSidecarOutput {
                exit_code: Some(0),
                stdout: br#"{"servers":[{"baseUrl":"http://localhost:9999/v1","label":"Ollama","models":[],"reachable":false,"error":"sem resposta"}],"defaultBaseUrl":"http://localhost:9999/v1","defaultModel":null}"#.to_vec(),
                stderr: Vec::new(),
            })
        })
        .expect("an offline server is a valid result the UI must render");

        assert!(!result.servers[0].reachable);
        assert_eq!(result.default_model, None);
    }

    #[test]
    fn model_discovery_rejects_an_engine_url_that_could_be_read_as_another_switch() {
        for hostile in [
            "--engine-url",
            "http://localhost:1 --tm",
            " http://localhost:1",
        ] {
            let error = discover_models_from_sidecar(Some(hostile), |_| {
                panic!("the sidecar must not run for {hostile}")
            })
            .expect_err("hostile engine URL must be rejected before spawning");
            assert!(matches!(error, CommandError::InvalidEngineUrl));
        }
        assert!(validate_engine_url("http://localhost:11434/v1").is_ok());
    }

    #[test]
    fn model_discovery_surfaces_a_failed_sidecar_exit() {
        let error = discover_models_from_sidecar(None, |_| {
            Ok(AdapterDetectionSidecarOutput {
                exit_code: Some(2),
                stdout: Vec::new(),
                stderr: b"boom".to_vec(),
            })
        })
        .expect_err("a non-zero exit is an execution failure, not a discovery result");

        assert!(matches!(error, CommandError::EngineDiscoverySidecar(detail) if detail == "boom"));
    }

    #[test]
    fn adapter_detection_executes_only_the_declared_read_only_sidecar_command() {
        let root = std::env::temp_dir().join(format!("tdg-adapter-{}", std::process::id()));
        fs::create_dir_all(&root).expect("create adapter fixture");

        let result = detect_adapter_from_sidecar(&root, |command| {
            assert_eq!(command.program.runtime_name(), "extract_non_english_text");
            assert_eq!(command.args.len(), 2);
            assert_eq!(command.args[0], root.as_os_str());
            assert_eq!(command.args[1], "--detect-adapter");
            assert!(command.required_artifact_kinds.is_empty());
            Ok(AdapterDetectionSidecarOutput {
                exit_code: Some(0),
                stdout: br#"{"engine":"renpy","adapter":"renpy","metadata":{"rpy_count":1}}"#
                    .to_vec(),
                stderr: Vec::new(),
            })
        })
        .expect("parse adapter detection");

        assert_eq!(result.engine, "renpy");
        assert_eq!(result.metadata["rpy_count"], 1);
        fs::remove_dir_all(root).expect("remove adapter fixture");
    }

    #[test]
    fn scan_writes_artifacts_under_the_managed_project_directory() {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join(".task-9-tests")
            .join(format!("scan-output-prefix-{}", std::process::id()));
        let _cleanup = TestWorkspaceCleanup(root.clone());
        let project = root.join("projects").join("lulumachi");
        let game = root.join("game");
        fs::create_dir_all(&project).expect("create managed project");
        fs::create_dir_all(&game).expect("create game fixture");

        let runner = CapturingRunner::new(vec![RunnerEvent::Exited(0)]);
        let captured = runner.command.clone();
        let supervisor = JobSupervisor::new(Arc::new(runner));
        let (sender, _receiver) = mpsc::channel();

        start_scan_job(
            &supervisor,
            &project,
            ScanRequest {
                roots: vec![game],
                output_base: project.clone(),
                max_file_mb: 32,
                scan_options: ScanOptions::default(),
            },
            sender,
        )
        .expect("start scan");

        let command = captured
            .lock()
            .expect("command lock")
            .clone()
            .expect("captured command");
        let output_argument = command
            .args
            .windows(2)
            .find(|arguments| arguments[0] == "--out")
            .expect("scan output argument")[1]
            .clone();

        assert_eq!(output_argument, project.join("scan").into_os_string());
    }

    #[test]
    fn injected_snapshot_file_is_rejected_at_spawn_boundary_without_starting_sidecar() {
        let (root, projects, snapshot, state, authorization_token) =
            confirmed_apply_fixture("apply-preflight-injected");
        let _cleanup = TestWorkspaceCleanup(root);
        fs::write(snapshot.join("injected.txt"), "not approved")
            .expect("inject file after confirmation");

        let runner = CountingRunner::default();
        let starts = runner.starts.clone();
        let supervisor = JobSupervisor::new(Arc::new(runner));
        let reports = Mutex::new(state);
        let (sender, _receiver) = mpsc::channel();
        let result = start_confirmed_apply(
            &supervisor,
            &projects,
            &reports,
            &authorization_token,
            sender,
        );

        assert!(matches!(
            result,
            Err(CommandError::Job(
                SupervisorError::Preflight(_) | SupervisorError::SafePreflight(_)
            ))
        ));
        assert_eq!(starts.load(Ordering::SeqCst), 0);
    }

    #[test]
    fn substituted_snapshot_file_is_rejected_at_spawn_boundary_without_starting_sidecar() {
        let (root, projects, snapshot, state, authorization_token) =
            confirmed_apply_fixture("apply-preflight-substituted");
        let _cleanup = TestWorkspaceCleanup(root);
        let translated_file = snapshot.join("data.txt");
        make_test_file_writable(&translated_file);
        fs::write(translated_file, "attacker bytes").expect("substitute file after confirmation");

        assert_apply_preflight_rejected(&projects, state, &authorization_token);
    }

    #[test]
    fn missing_snapshot_file_is_rejected_at_spawn_boundary_without_starting_sidecar() {
        let (root, projects, snapshot, state, authorization_token) =
            confirmed_apply_fixture("apply-preflight-missing");
        let _cleanup = TestWorkspaceCleanup(root);
        let translated_file = snapshot.join("data.txt");
        make_test_file_writable(&translated_file);
        fs::remove_file(translated_file).expect("remove file after confirmation");

        assert_apply_preflight_rejected(&projects, state, &authorization_token);
    }

    #[test]
    fn changed_snapshot_manifest_is_rejected_at_spawn_boundary_without_starting_sidecar() {
        let (root, projects, snapshot, state, authorization_token) =
            confirmed_apply_fixture("apply-preflight-manifest");
        let _cleanup = TestWorkspaceCleanup(root);
        let manifest = snapshot.join("applied_manifest.json");
        fs::write(manifest, b"{}").expect("change manifest after confirmation");

        assert_apply_preflight_rejected(&projects, state, &authorization_token);
    }

    #[test]
    fn restore_manifest_registration_refreshes_the_hash_after_the_job_finishes() {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join(".task-6-tests")
            .join(format!("restore-manifest-refresh-{}", std::process::id()));
        let _cleanup = TestWorkspaceCleanup(root.clone());
        let projects = root.join("projects");
        let game = root.join("game");
        let original = game.join("data.txt");
        let backup = game.join("data.txt.bak");
        let manifest = projects
            .join("game-1")
            .join("translated")
            .join("applied_manifest.json");
        fs::create_dir_all(&game).expect("create game");
        fs::create_dir_all(manifest.parent().expect("manifest parent"))
            .expect("create manifest parent");
        fs::write(&original, "translated").expect("write game file");
        fs::write(&backup, "original").expect("write backup");
        let manifest_document = serde_json::json!({
            "game_root": game,
            "entries": [{
                "file": "data.txt",
                "bak": backup,
                "sha256_before": format!("{:x}", sha2::Sha256::digest(b"original"))
            }]
        });
        fs::write(
            &manifest,
            serde_json::to_vec(&manifest_document).expect("serialize manifest"),
        )
        .expect("write manifest");
        let mut reports = ReportState::default();
        let tracker = ManifestRegistrationTracker::default();
        let first = tracker
            .record(&mut reports, &projects, "restoreManifest", &manifest)
            .expect("register emitted manifest")
            .expect("manifest kind");

        let mut restored_document = manifest_document;
        restored_document["restored"] = serde_json::json!([{"file": "data.txt", "ok": true}]);
        fs::write(
            &manifest,
            serde_json::to_vec(&restored_document).expect("serialize restored manifest"),
        )
        .expect("update restored manifest");
        let refreshed = tracker
            .refresh_after_finish(&mut reports, &projects)
            .expect("refresh manifest")
            .expect("tracked manifest");

        assert_ne!(first, refreshed);
        assert_eq!(
            reports.latest_manifest_artifact_id().expect("latest"),
            refreshed
        );
        assert!(reports
            .prepare_restore(PrepareRestoreRequest {
                manifest_artifact_id: reports.latest_manifest_artifact_id().expect("latest"),
            })
            .is_ok());
    }

    /// `write_csv_report` trunca o relatorio e so retry/reapply fazem merge.
    /// Com a saida sugerida caindo na pasta do projeto, um clique em iniciar
    /// substituia um resultado pronto sem aviso: as traducoes e as decisoes
    /// de revisao ja registradas sumiam. O processo nem chega a nascer.
    #[test]
    fn translation_refuses_to_start_over_an_existing_report_instead_of_overwriting_it() {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join(".task-11-tests")
            .join(format!("report-overwrite-{}", std::process::id()));
        let _cleanup = TestWorkspaceCleanup(root.clone());
        let projects = root.join("projects");
        let project = projects.join("lulumachi");
        let output = project.join("traduzido");
        let scan = project.join("scan.jsonl");
        fs::create_dir_all(&output).expect("create output");
        fs::write(&scan, "{}
").expect("write scan");
        fs::write(output.join(REVIEW_REPORT_NAME), "item_id,status
1,llm
")
            .expect("write existing report");
        let runner = CountingRunner::default();
        let starts = runner.starts.clone();
        let supervisor = JobSupervisor::new(Arc::new(runner));
        let (sender, _receiver) = mpsc::channel();

        let result = start_translation_for_project(
            &supervisor,
            &project,
            TranslationRequest {
                scan_jsonl: scan.clone(),
                output_dir: output.clone(),
                mode: Operation::Translate,
                chunk_size: 1,
                engine_url: None,
                engine_model: None,
            },
            sender,
        );

        assert_eq!(result, Err(CommandError::ReportWouldBeOverwritten));
        assert_eq!(starts.load(Ordering::SeqCst), 0);
        assert_eq!(
            fs::read_to_string(output.join(REVIEW_REPORT_NAME)).expect("report kept"),
            "item_id,status
1,llm
"
        );

        // Uma pasta de saida ainda sem relatorio segue livre.
        let fresh = project.join("traduzido-2");
        fs::create_dir_all(&fresh).expect("create fresh output");
        let (sender, _receiver) = mpsc::channel();
        let fresh_result = start_translation_for_project(
            &supervisor,
            &project,
            TranslationRequest {
                scan_jsonl: scan,
                output_dir: fresh,
                mode: Operation::Translate,
                chunk_size: 1,
                engine_url: None,
                engine_model: None,
            },
            sender,
        );
        // O runner de teste recusa executar de proposito; o que importa e que
        // a guarda deixou passar e a requisicao chegou ao spawn.
        assert!(
            !matches!(fresh_result, Err(CommandError::ReportWouldBeOverwritten)),
            "pasta sem relatorio nao pode ser barrada, veio {fresh_result:?}"
        );
        assert_eq!(starts.load(Ordering::SeqCst), 1);
    }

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
            engine_url: None,
            engine_model: None,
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

    #[test]
    fn managed_translation_scope_is_the_scan_project_and_rejects_cross_project_output() {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join(".task-11-tests")
            .join(format!("project-scope-{}", std::process::id()));
        let _cleanup = TestWorkspaceCleanup(root.clone());
        let projects = root.join("projects");
        let first = projects.join("game-1");
        let second = projects.join("game-2");
        let scan = first.join("scans").join("run.jsonl");
        let output = first.join("reports");
        fs::create_dir_all(scan.parent().expect("scan parent")).expect("create scan parent");
        fs::create_dir_all(&output).expect("create output");
        fs::create_dir_all(&second).expect("create second project");
        fs::write(&scan, "{}\n").expect("write scan");

        assert_eq!(
            translation_project(&projects, &scan, &output, 1).expect("same project"),
            first.canonicalize().expect("canonical project")
        );
        assert!(translation_project(&projects, &scan, &second, 1).is_err());
    }

    #[test]
    fn retry_no_tokens_and_low_cost_reject_invalid_project_inputs_without_spawning() {
        let runner = CountingRunner::default();
        let starts = runner.starts.clone();
        let supervisor = JobSupervisor::new(Arc::new(runner));
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..");
        let scan = root.join("translation_reference/tests/fixtures/report/sample_scan.jsonl");
        let output = root.join("desktop");

        let (retry_sender, _retry_receiver) = mpsc::channel();
        assert!(start_retry_in_project(
            &supervisor,
            &root,
            RetryRequest {
                scan_jsonl: scan.clone(),
                output_dir: output.clone(),
                item_ids: vec!["T0001".into()],
                chunk_size: 0,
                force_engine: false,
                game_tm: None,
                global_tm: None,
                engine_url: None,
                engine_model: None
            },
            retry_sender
        )
        .is_err());
        let (tokens_sender, _tokens_receiver) = mpsc::channel();
        assert!(start_no_tokens_in_project(
            &supervisor,
            &root.join("desktop"),
            NoTokensRequest {
                scan_jsonl: scan.clone(),
                output_dir: output.clone(),
                engine_name: "game".into(),
            },
            tokens_sender
        )
        .is_err());
        let (low_cost_sender, _low_cost_receiver) = mpsc::channel();
        assert!(start_low_cost_in_project(
            &supervisor,
            &root,
            LowCostRequest {
                scan_jsonl: scan,
                output_dir: output,
                chunk_size: 1,
                threshold: 0,
                engine_url: None,
                engine_model: None
            },
            low_cost_sender
        )
        .is_err());

        assert_eq!(starts.load(Ordering::SeqCst), 0);
    }

    #[test]
    fn selected_retry_resolves_registered_artifacts_into_supervisor_arguments_and_project_scope() {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join(".task-10-tests")
            .join(format!("selected-retry-integration-{}", std::process::id()));
        let _cleanup = TestWorkspaceCleanup(root.clone());
        let projects = root.join("projects");
        let project = projects.join("game-1");
        let scan = project.join("scans").join("run-42.jsonl");
        let output = project.join("reports");
        let report = output.join("translation_report.csv");
        let other_project_report = projects
            .join("game-2")
            .join("reports")
            .join("translation_report.csv");
        fs::create_dir_all(scan.parent().expect("scan parent")).expect("create scans");
        fs::create_dir_all(&output).expect("create output");
        fs::create_dir_all(other_project_report.parent().expect("other report parent"))
            .expect("create other project");
        fs::write(&scan, "{}\n").expect("write scan");
        fs::write(
            &report,
            "item_id,status,file,line,source,translated,notes\n2,needs_review,a.txt,2,ola,,\n9,failed,b.txt,9,mundo,,\n",
        )
        .expect("write report");
        fs::write(&other_project_report, "outside").expect("write other report");

        let mut state = ReportState::default();
        state
            .register_retry_association(&projects, &scan, &output, &report)
            .expect("register association");
        let page = state
            .load_review(
                &projects,
                crate::reports::ReviewRequest {
                    project_id: "game-1".into(),
                    status: None,
                    sort_by: crate::reports::ReviewSort::ItemId,
                    sort_direction: crate::reports::SortDirection::Ascending,
                    page: 0,
                    page_size: 25,
                },
            )
            .expect("load review");
        let request = crate::contracts::RetrySelectionRequest {
            project_id: "game-1".into(),
            report_artifact_id: page.report_artifact_id.expect("report artifact id"),
            item_ids: vec!["2".into(), "9".into()],
        };
        assert_eq!(
            serde_json::to_value(&request).expect("serialize request"),
            serde_json::json!({
                "projectId": "game-1",
                "reportArtifactId": request.report_artifact_id,
                "itemIds": ["2", "9"]
            })
        );

        let runner = CapturingRunner::new(vec![
            artifact_event("translationCsv", &other_project_report),
            artifact_event("translationReport", &report),
            RunnerEvent::Exited(0),
        ]);
        let captured = runner.command.clone();
        let supervisor = JobSupervisor::new(Arc::new(runner));
        let reports = Mutex::new(state);
        let (sender, receiver) = mpsc::channel();

        start_selected_retry_in_project(&supervisor, &projects, &reports, request, sender)
            .expect("start selected retry");

        let command = captured
            .lock()
            .expect("capture lock")
            .clone()
            .expect("captured command");
        assert_eq!(
            command.args,
            vec![
                "retry".into(),
                "--scan".into(),
                scan.canonicalize()
                    .expect("canonical scan")
                    .into_os_string(),
                "--out-dir".into(),
                output
                    .canonicalize()
                    .expect("canonical output")
                    .into_os_string(),
                "--item-ids".into(),
                "2,9".into(),
                "--chunk-size".into(),
                "10".into(),
                "--events-jsonl".into(),
            ]
        );
        let events = collect_until_finished(&receiver);
        assert!(events.iter().any(|event| matches!(
            event,
            crate::contracts::JobEvent::Log { message, .. }
                if message.contains("ignored invalid worker artifact")
        )));
        assert!(events.iter().any(|event| matches!(
            event,
            crate::contracts::JobEvent::Finished {
                outcome: crate::contracts::JobOutcome::Failed,
                ..
            }
        )));
    }

    #[test]
    fn selected_retry_rechecks_registered_scan_before_supervisor_spawn() {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join(".task-10-tests")
            .join(format!("selected-retry-preflight-{}", std::process::id()));
        let _cleanup = TestWorkspaceCleanup(root.clone());
        let projects = root.join("projects");
        let project = projects.join("game-1");
        let scan = project.join("scans").join("run.jsonl");
        let output = project.join("reports");
        let report = output.join("translation_report.csv");
        fs::create_dir_all(scan.parent().expect("scan parent")).expect("create scans");
        fs::create_dir_all(&output).expect("create output");
        fs::write(&scan, "{}\n").expect("write scan");
        fs::write(
            &report,
            "item_id,status,file,line,source,translated,notes\n1,failed,a.txt,1,ola,,\n",
        )
        .expect("write report");
        let mut state = ReportState::default();
        state
            .register_retry_association(&projects, &scan, &output, &report)
            .expect("register association");
        let page = state
            .load_review(
                &projects,
                crate::reports::ReviewRequest {
                    project_id: "game-1".into(),
                    status: None,
                    sort_by: crate::reports::ReviewSort::ItemId,
                    sort_direction: crate::reports::SortDirection::Ascending,
                    page: 0,
                    page_size: 25,
                },
            )
            .expect("load review");
        fs::write(&scan, "{\"changed\":true}\n").expect("alter scan");
        let runner = CountingRunner::default();
        let starts = runner.starts.clone();
        let supervisor = JobSupervisor::new(Arc::new(runner));
        let reports = Mutex::new(state);
        let (sender, _receiver) = mpsc::channel();

        let result = start_selected_retry_in_project(
            &supervisor,
            &projects,
            &reports,
            crate::contracts::RetrySelectionRequest {
                project_id: "game-1".into(),
                report_artifact_id: page.report_artifact_id.expect("report artifact id"),
                item_ids: vec!["1".into()],
            },
            sender,
        );

        assert!(matches!(
            result,
            Err(CommandError::Job(
                SupervisorError::Preflight(_) | SupervisorError::SafePreflight(_)
            ))
        ));
        assert_eq!(starts.load(Ordering::SeqCst), 0);
    }

    #[test]
    fn selected_retry_refreshes_review_with_exact_source_association_end_to_end() {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join(".task-10-tests")
            .join(format!("selected-retry-refresh-{}", std::process::id()));
        let _cleanup = TestWorkspaceCleanup(root.clone());
        let projects = root.join("projects");
        let project = projects.join("game-1");
        let output = project.join("reports");
        let report = output.join("translation_report.csv");
        let scan_one = project.join("scans").join("run-1.jsonl");
        let scan_two = project.join("scans").join("run-2.jsonl");
        let game_one = root.join("game-one");
        let game_two = root.join("game-two");
        fs::create_dir_all(scan_one.parent().expect("scan parent")).expect("create scans");
        fs::create_dir_all(&output).expect("create output");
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
        .expect("write competing report bytes");
        let competing_report_id = state
            .register_retry_association(&projects, &scan_two, &output, &report)
            .expect("register competing report");
        fs::write(
            &report,
            "item_id,status,file,line,source,translated,notes\n1,failed,data.txt,1,ola,,\n",
        )
        .expect("restore originating report bytes before retry");
        let current_origin_report_id = state
            .register_retry_report_from_source(&originating_report_id, &report)
            .expect("register current originating report");
        let request = RetrySelectionRequest {
            project_id: "game-1".into(),
            report_artifact_id: current_origin_report_id.clone(),
            item_ids: vec!["1".into()],
        };
        let reports = Arc::new(Mutex::new(state));
        let (finished_sender, finished_receiver) = mpsc::channel();
        let sink = RetrySourceRegisteringSink {
            reports: reports.clone(),
            projects_dir: projects.clone(),
            registration: TranslationArtifactRegistration::RetrySource {
                report_artifact_id: current_origin_report_id.clone(),
            },
            finished_sender,
        };
        let runner = MutatingRunner::new(
            &report,
            "item_id,status,file,line,source,translated,notes\n1,llm,data.txt,1,ola,hello,\n",
            vec![
                artifact_event("translationCsv", &report),
                RunnerEvent::Exited(0),
            ],
        );
        let supervisor = JobSupervisor::new(Arc::new(runner));

        start_selected_retry_in_project(&supervisor, &projects, reports.as_ref(), request, sink)
            .expect("start selected retry");
        finished_receiver
            .recv_timeout(std::time::Duration::from_secs(1))
            .expect("wait for selected retry completion");

        let mut reports = reports.lock().expect("reports lock");
        let refreshed_page = reports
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
            .expect("load refreshed review");
        let refreshed_report_id = refreshed_page
            .report_artifact_id
            .expect("refreshed report artifact id");

        assert_ne!(refreshed_report_id, current_origin_report_id);
        assert_ne!(refreshed_report_id, competing_report_id);
        let summary = reports
            .prepare_apply(
                &projects,
                PrepareApplyRequest {
                    report_artifact_id: refreshed_report_id,
                },
            )
            .expect("prepare apply from refreshed retry report");
        assert_eq!(
            summary.game_root,
            game_one.canonicalize().expect("canonical first game")
        );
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

    #[derive(Clone)]
    struct CapturingRunner {
        command: Arc<Mutex<Option<SidecarCommand>>>,
        events: Arc<Mutex<Vec<RunnerEvent>>>,
    }

    impl CapturingRunner {
        fn new(events: Vec<RunnerEvent>) -> Self {
            Self {
                command: Arc::new(Mutex::new(None)),
                events: Arc::new(Mutex::new(events)),
            }
        }
    }

    impl JobRunner for CapturingRunner {
        fn spawn(&self, command: SidecarCommand) -> Result<SpawnedJob, RunnerError> {
            *self.command.lock().expect("command lock") = Some(command);
            Ok(SpawnedJob::new(
                Box::new(CapturedJob {
                    events: self.events.lock().expect("events lock").drain(..).collect(),
                }),
                Arc::new(NoopControl),
            ))
        }
    }

    #[derive(Clone)]
    struct MutatingRunner {
        report_path: PathBuf,
        report_contents: String,
        events: Arc<Mutex<Vec<RunnerEvent>>>,
    }

    impl MutatingRunner {
        fn new(report_path: &Path, report_contents: &str, events: Vec<RunnerEvent>) -> Self {
            Self {
                report_path: report_path.to_path_buf(),
                report_contents: report_contents.to_owned(),
                events: Arc::new(Mutex::new(events)),
            }
        }
    }

    impl JobRunner for MutatingRunner {
        fn spawn(&self, _command: SidecarCommand) -> Result<SpawnedJob, RunnerError> {
            Ok(SpawnedJob::new(
                Box::new(MutatingJob {
                    report_path: self.report_path.clone(),
                    report_contents: self.report_contents.clone(),
                    mutated: false,
                    events: self.events.lock().expect("events lock").drain(..).collect(),
                }),
                Arc::new(NoopControl),
            ))
        }
    }

    struct CapturedJob {
        events: std::collections::VecDeque<RunnerEvent>,
    }

    impl RunningJob for CapturedJob {
        fn next_event(&mut self) -> Option<RunnerEvent> {
            self.events.pop_front()
        }
    }

    struct MutatingJob {
        report_path: PathBuf,
        report_contents: String,
        mutated: bool,
        events: std::collections::VecDeque<RunnerEvent>,
    }

    impl RunningJob for MutatingJob {
        fn next_event(&mut self) -> Option<RunnerEvent> {
            if !self.mutated {
                fs::write(&self.report_path, &self.report_contents).expect("mutate report");
                self.mutated = true;
            }
            self.events.pop_front()
        }
    }

    struct NoopControl;

    impl JobControl for NoopControl {
        fn cancel(&self) -> Result<bool, RunnerError> {
            Ok(true)
        }
    }

    fn artifact_event(kind: &str, path: &std::path::Path) -> RunnerEvent {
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

    #[derive(Clone)]
    struct RetrySourceRegisteringSink {
        reports: Arc<Mutex<ReportState>>,
        projects_dir: PathBuf,
        registration: TranslationArtifactRegistration,
        finished_sender: mpsc::Sender<()>,
    }

    impl JobEventSink for RetrySourceRegisteringSink {
        fn send(&self, event: crate::contracts::JobEvent) {
            if let crate::contracts::JobEvent::Artifact { kind, path, .. } = &event {
                if kind == "translationCsv" {
                    register_translation_csv_artifact(
                        &mut self.reports.lock().expect("reports lock"),
                        &self.projects_dir,
                        &self.registration,
                        Path::new(path),
                    )
                    .expect("register retry-source report");
                }
            }
            if matches!(event, crate::contracts::JobEvent::Finished { .. }) {
                let _ = self.finished_sender.send(());
            }
        }
    }

    fn collect_until_finished(
        receiver: &mpsc::Receiver<crate::contracts::JobEvent>,
    ) -> Vec<crate::contracts::JobEvent> {
        let mut events = Vec::new();
        while let Ok(event) = receiver.recv_timeout(std::time::Duration::from_secs(1)) {
            let finished = matches!(event, crate::contracts::JobEvent::Finished { .. });
            events.push(event);
            if finished {
                break;
            }
        }
        events
    }

    fn confirmed_apply_fixture(label: &str) -> (PathBuf, PathBuf, PathBuf, ReportState, String) {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join(".task-6-tests")
            .join(format!("{label}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root);
        let projects = root.join("projects");
        let translated = projects.join("game-1").join("translated");
        let scan = projects.join("game-1").join("scans").join("run-1.jsonl");
        let game = root.join("game");
        fs::create_dir_all(&translated).expect("create translated directory");
        fs::create_dir_all(scan.parent().expect("scan parent")).expect("create scan parent");
        fs::create_dir_all(&game).expect("create game directory");
        fs::write(translated.join("data.txt"), "approved bytes").expect("write translation");
        let report = translated.join("translation_report.csv");
        fs::write(&report, "item_id,status\n1,llm\n").expect("write report");
        fs::write(&scan, serde_json::json!({ "root": game }).to_string()).expect("write scan");
        let mut state = ReportState::default();
        let report_artifact_id = state
            .register_retry_association(&projects, &scan, &translated, &report)
            .expect("register association");
        let summary = state
            .prepare_apply(
                &projects,
                crate::contracts::PrepareApplyRequest { report_artifact_id },
            )
            .expect("prepare apply");
        let authorization = state
            .confirm_apply(
                summary
                    .confirmation_token
                    .as_deref()
                    .expect("confirmation token"),
                &summary.summary_hash,
            )
            .expect("confirm apply");
        let snapshots_dir = projects.join(".apply-snapshots");
        let snapshot = fs::read_dir(&snapshots_dir)
            .expect("read apply snapshots")
            .filter_map(|entry| entry.ok().map(|entry| entry.path()))
            .find(|path| path.is_dir())
            .expect("snapshot directory");
        (
            root,
            projects,
            snapshot,
            state,
            authorization.authorization_token,
        )
    }

    fn assert_apply_preflight_rejected(
        projects: &std::path::Path,
        state: ReportState,
        authorization_token: &str,
    ) {
        let runner = CountingRunner::default();
        let starts = runner.starts.clone();
        let supervisor = JobSupervisor::new(Arc::new(runner));
        let reports = Mutex::new(state);
        let (sender, _receiver) = mpsc::channel();
        let result =
            start_confirmed_apply(&supervisor, projects, &reports, authorization_token, sender);

        match result {
            Err(CommandError::Job(SupervisorError::Preflight(_))) => {}
            Err(CommandError::Job(SupervisorError::SafePreflight(error))) => {
                assert_eq!(error.message, "A autorização não foi concluída.");
                assert!(error.validation_issue.is_some());
            }
            other => panic!("unexpected preflight result: {other:?}"),
        }
        assert_eq!(starts.load(Ordering::SeqCst), 0);
    }

    #[allow(clippy::permissions_set_readonly_false)]
    fn make_test_file_writable(path: &std::path::Path) {
        let mut permissions = fs::metadata(path).expect("snapshot metadata").permissions();
        #[cfg(windows)]
        permissions.set_readonly(false);
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            permissions.set_mode(permissions.mode() | 0o200);
        }
        fs::set_permissions(path, permissions).expect("make snapshot writable for attack");
    }

    struct TestWorkspaceCleanup(PathBuf);

    impl Drop for TestWorkspaceCleanup {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
            if let Some(parent) = self.0.parent() {
                let _ = fs::remove_dir(parent);
            }
        }
    }
}
