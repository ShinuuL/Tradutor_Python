use serde::{Deserialize, Serialize};
use std::path::PathBuf;
use thiserror::Error;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub enum Operation {
    Scan,
    Translate,
    Retry,
    NoTokens,
    LowCost,
    Apply,
    Restore,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub enum JobOutcome {
    Succeeded,
    NeedsReview,
    Failed,
    Cancelled,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ScanRequest {
    pub roots: Vec<PathBuf>,
    pub output_base: PathBuf,
    pub max_file_mb: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct TranslationRequest {
    pub scan_jsonl: PathBuf,
    pub output_dir: PathBuf,
    pub mode: Operation,
    pub chunk_size: u8,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "camelCase")]
pub enum JobEvent {
    Progress { completed: u64, total: u64 },
    Artifact { kind: String, path: PathBuf },
    Summary { outcome: JobOutcome },
    Error { message: String, exit_code: i32 },
}

#[derive(Debug, Error, PartialEq, Eq)]
pub enum ContractError {
    #[error("at least one scan root is required")]
    MissingRoots,
    #[error("maxFileMb must be between 1 and 4096")]
    InvalidMaxFileMb,
    #[error("chunkSize must be between 1 and 50")]
    InvalidChunkSize,
    #[error("translation mode is not supported by this request")]
    InvalidTranslationMode,
}

impl ScanRequest {
    pub fn validate(&self) -> Result<(), ContractError> {
        if self.roots.is_empty() {
            return Err(ContractError::MissingRoots);
        }
        if !(1..=4096).contains(&self.max_file_mb) {
            return Err(ContractError::InvalidMaxFileMb);
        }
        Ok(())
    }
}

impl TranslationRequest {
    pub fn validate(&self) -> Result<(), ContractError> {
        if !(1..=50).contains(&self.chunk_size) {
            return Err(ContractError::InvalidChunkSize);
        }
        if matches!(self.mode, Operation::Scan | Operation::Apply | Operation::Restore) {
            return Err(ContractError::InvalidTranslationMode);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn serializes_requests_in_camel_case_without_free_arguments() {
        let request = ScanRequest {
            roots: vec![PathBuf::from("C:/Jogos/日本語")],
            output_base: PathBuf::from("C:/Reports/scan"),
            max_file_mb: 32,
        };
        let value = serde_json::to_value(request).expect("serialize request");
        assert_eq!(value["outputBase"], "C:/Reports/scan");
        assert_eq!(value["maxFileMb"], 32);
        assert!(value.get("args").is_none());
    }

    #[test]
    fn rejects_out_of_range_request_values() {
        let request = TranslationRequest {
            scan_jsonl: PathBuf::from("scan.jsonl"),
            output_dir: PathBuf::from("output"),
            mode: Operation::Translate,
            chunk_size: 51,
        };
        assert_eq!(request.validate(), Err(ContractError::InvalidChunkSize));
    }
}
