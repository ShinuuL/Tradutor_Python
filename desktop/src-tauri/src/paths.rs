use std::path::{Path, PathBuf};
use tauri::{AppHandle, Manager};
use thiserror::Error;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AppPaths {
    pub app_data_dir: PathBuf,
    pub config_dir: PathBuf,
    pub logs_dir: PathBuf,
    pub state_dir: PathBuf,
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
    #[error("report must be an existing file")]
    ReportNotFile,
    #[error("artifact is outside the managed project directory")]
    UnknownArtifact,
}

impl AppPaths {
    pub fn resolve(app_handle: &AppHandle) -> Result<Self, AppError> {
        let app_data_dir = app_handle.path().app_local_data_dir()?;
        let documents_dir = app_handle.path().document_dir()?;
        let paths = Self::from_roots(app_data_dir, documents_dir);
        for directory in [
            &paths.config_dir,
            &paths.logs_dir,
            &paths.state_dir,
            &paths.tm_dir,
            &paths.projects_dir,
        ] {
            std::fs::create_dir_all(directory)?;
        }
        Ok(paths)
    }
    pub fn from_roots(app_data_dir: PathBuf, documents_dir: PathBuf) -> Self {
        Self {
            config_dir: app_data_dir.join("config"),
            logs_dir: app_data_dir.join("logs"),
            state_dir: app_data_dir.join("state"),
            tm_dir: app_data_dir.join("translation-memory"),
            projects_dir: documents_dir.join("TradutorDGames"),
            app_data_dir,
        }
    }
    pub fn global_tm_path(&self) -> PathBuf {
        self.tm_dir.join("global.jsonl")
    }
    pub fn sqlite_tm_path(&self) -> PathBuf {
        self.tm_dir.join("tm.sqlite")
    }
    pub fn validate_known_artifact(&self, path: &Path) -> Result<(), AppError> {
        let root = self
            .projects_dir
            .canonicalize()
            .map_err(|_| AppError::UnknownArtifact)?;
        let target = path.canonicalize().map_err(|_| AppError::ReportNotFile)?;
        if !target.starts_with(root) {
            return Err(AppError::UnknownArtifact);
        }
        Ok(())
    }
    pub fn validate_report_path(&self, path: &Path) -> Result<(), AppError> {
        self.validate_known_artifact(path)?;
        if !path.is_file() {
            return Err(AppError::ReportNotFile);
        }
        if path
            .extension()
            .and_then(|value| value.to_str())
            .map(|value| value.eq_ignore_ascii_case("jsonl"))
            != Some(true)
        {
            return Err(AppError::InvalidReportExtension);
        }
        Ok(())
    }
    pub fn is_known_artifact(&self, path: &Path) -> bool {
        self.validate_known_artifact(path).is_ok()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn resolves_unicode_paths_without_install_directory() {
        let paths = AppPaths::from_roots(
            PathBuf::from("C:/Users/Ana/AppData/Local/TradutorDGames"),
            PathBuf::from("C:/Users/Ana/Documents/日本語"),
        );
        assert_eq!(
            paths.projects_dir,
            PathBuf::from("C:/Users/Ana/Documents/日本語/TradutorDGames")
        );
        assert_eq!(
            paths.state_dir,
            PathBuf::from("C:/Users/Ana/AppData/Local/TradutorDGames/state")
        );
        assert!(paths.tm_dir.ends_with("translation-memory"));
        assert_eq!(
            paths.global_tm_path(),
            PathBuf::from(
                "C:/Users/Ana/AppData/Local/TradutorDGames/translation-memory/global.jsonl"
            )
        );
        assert_eq!(
            paths.sqlite_tm_path(),
            PathBuf::from("C:/Users/Ana/AppData/Local/TradutorDGames/translation-memory/tm.sqlite")
        );
    }
    #[test]
    fn validates_jsonl_reports_and_rejects_unknown_artifacts() {
        let root = std::env::temp_dir().join(format!("tdg-paths-{}", std::process::id()));
        let projects = root.join("documents").join("TradutorDGames");
        std::fs::create_dir_all(&projects).expect("create projects");
        let paths = AppPaths::from_roots(root.join("appdata"), root.join("documents"));
        let report = projects.join("SCAN.JSONL");
        let csv = projects.join("result.csv");
        std::fs::write(&report, "{}").expect("write report");
        std::fs::write(&csv, "x").expect("write csv");
        assert!(paths.validate_report_path(&report).is_ok());
        assert!(matches!(
            paths.validate_report_path(&projects),
            Err(AppError::ReportNotFile)
        ));
        assert!(paths.is_known_artifact(&csv));
        assert!(!paths.is_known_artifact(&projects.join("..\\outside.jsonl")));
        std::fs::remove_dir_all(root).expect("cleanup");
    }
}
