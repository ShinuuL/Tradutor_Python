use crate::commands::args::SidecarCommand;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use tauri::async_runtime::block_on;
use tauri_plugin_shell::process::{CommandChild, CommandEvent};
use tauri_plugin_shell::ShellExt;
use thiserror::Error;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum RunnerEvent {
    Stdout(String),
    Stderr(String),
    Error(String),
    Exited(i32),
}

#[derive(Debug, Error, Clone, PartialEq, Eq)]
pub enum RunnerError {
    #[error("could not start sidecar: {0}")]
    Spawn(String),
    #[error("could not cancel sidecar: {0}")]
    Cancel(String),
}

pub trait RunningJob: Send {
    fn next_event(&mut self) -> Option<RunnerEvent>;
}

pub trait JobControl: Send + Sync {
    /// Returns `true` only when this call actually requested cancellation.
    fn cancel(&self) -> Result<bool, RunnerError>;
}

pub struct SpawnedJob {
    pub process: Box<dyn RunningJob>,
    pub control: Arc<dyn JobControl>,
}

impl SpawnedJob {
    pub fn new(process: Box<dyn RunningJob>, control: Arc<dyn JobControl>) -> Self {
        Self { process, control }
    }
}

pub trait JobRunner: Send + Sync {
    fn spawn(&self, command: SidecarCommand) -> Result<SpawnedJob, RunnerError>;
}

#[derive(Clone)]
pub struct ShellRunner {
    app_handle: tauri::AppHandle,
}

impl ShellRunner {
    pub fn new(app_handle: tauri::AppHandle) -> Self {
        Self { app_handle }
    }
}

impl JobRunner for ShellRunner {
    fn spawn(&self, command: SidecarCommand) -> Result<SpawnedJob, RunnerError> {
        let sidecar = self
            .app_handle
            .shell()
            .sidecar(command.program.bundled_path())
            .map_err(|error| RunnerError::Spawn(error.to_string()))
            .map(|command_builder| command_builder.args(command.args))?;
        let (receiver, child) = sidecar
            .spawn()
            .map_err(|error| RunnerError::Spawn(error.to_string()))?;
        let control = Arc::new(ShellControl::new(child));
        Ok(SpawnedJob::new(
            Box::new(ShellRunningJob { receiver }),
            control,
        ))
    }
}

struct ShellRunningJob {
    receiver: tauri::async_runtime::Receiver<CommandEvent>,
}

impl RunningJob for ShellRunningJob {
    fn next_event(&mut self) -> Option<RunnerEvent> {
        block_on(self.receiver.recv()).map(|event| match event {
            CommandEvent::Stdout(bytes) => {
                RunnerEvent::Stdout(String::from_utf8_lossy(&bytes).into_owned())
            }
            CommandEvent::Stderr(bytes) => {
                RunnerEvent::Stderr(String::from_utf8_lossy(&bytes).into_owned())
            }
            CommandEvent::Error(message) => RunnerEvent::Error(message),
            CommandEvent::Terminated(payload) => RunnerEvent::Exited(payload.code.unwrap_or(1)),
            _ => RunnerEvent::Error("unknown sidecar event".into()),
        })
    }
}

struct ShellControl {
    child: Mutex<Option<CommandChild>>,
    cancelled: AtomicBool,
}

impl ShellControl {
    fn new(child: CommandChild) -> Self {
        Self {
            child: Mutex::new(Some(child)),
            cancelled: AtomicBool::new(false),
        }
    }
}

impl JobControl for ShellControl {
    fn cancel(&self) -> Result<bool, RunnerError> {
        if self.cancelled.swap(true, Ordering::SeqCst) {
            return Ok(false);
        }
        let child = self
            .child
            .lock()
            .map_err(|_| RunnerError::Cancel("child lock poisoned".into()))?
            .take();
        match child {
            Some(child) => child
                .kill()
                .map(|_| true)
                .map_err(|error| RunnerError::Cancel(error.to_string())),
            None => Ok(false),
        }
    }
}
