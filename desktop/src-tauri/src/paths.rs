use std::path::{Path, PathBuf};
use tauri::{AppHandle, Manager};
use thiserror::Error;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AppPaths {
    pub app_data_dir: PathBuf,
    pub config_dir: PathBuf,
    pub logs_dir: PathBuf,
    pub tm_dir: PathBuf,
    pub projects_dir: PathBuf,
}

#[derive(Debug, Error)]
pub enum AppError {
    #[error("could not resolve application path: {0}")]
    ResolvePath(#[from] tauri::Error),
    #[error("could not create application path: {0}")]
    CreatePath(#[from] std::io::Error),
    #[error("report must use a .jsonl extension")]
    InvalidReportExtension,
    #[error("artifact is outside the managed project directory")]
    UnknownArtifact,
}

impl AppPaths {
    pub fn resolve(app_handle: &AppHandle) -> Result<Self, AppError> {
        let app_data_dir = app_handle.path().app_local_data_dir()?;
        let documents_dir = app_handle.path().document_dir()?;
        let paths = Self::from_roots(app_data_dir, documents_dir);
        for directory in [&paths.config_dir, &paths.logs_dir, &paths.tm_dir, &paths.projects_dir] { std::fs::create_dir_all(directory)?; }
        Ok(paths)
    }
    pub fn from_roots(app_data_dir: PathBuf, documents_dir: PathBuf) -> Self {
        Self { config_dir: app_data_dir.join("config"), logs_dir: app_data_dir.join("logs"), tm_dir: app_data_dir.join("tm"), projects_dir: documents_dir.join("TradutorDGames"), app_data_dir }
    }
    pub fn validate_report_path(&self, path: &Path) -> Result<(), AppError> { if path.extension().and_then(|value| value.to_str()) == Some("jsonl") { Ok(()) } else { Err(AppError::InvalidReportExtension) } }
    pub fn is_known_artifact(&self, path: &Path) -> bool { path.starts_with(&self.projects_dir) }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn resolves_unicode_paths_without_install_directory() { let paths = AppPaths::from_roots(PathBuf::from("C:/Users/Ana/AppData/Local/TradutorDGames"), PathBuf::from("C:/Users/Ana/Documents/日本語")); assert_eq!(paths.projects_dir, PathBuf::from("C:/Users/Ana/Documents/日本語/TradutorDGames")); assert!(paths.is_known_artifact(&paths.projects_dir.join("reports/scan.jsonl"))); }
    #[test]
    fn validates_jsonl_reports_and_rejects_unknown_artifacts() { let paths = AppPaths::from_roots(PathBuf::from("C:/appdata"), PathBuf::from("C:/documents")); assert!(paths.validate_report_path(Path::new("scan.jsonl")).is_ok()); assert!(matches!(paths.validate_report_path(Path::new("scan.csv")), Err(AppError::InvalidReportExtension))); assert!(!paths.is_known_artifact(Path::new("C:/Program Files/TradutorDGames/report.jsonl"))); }
}
