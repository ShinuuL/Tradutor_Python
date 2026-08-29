use crate::commands::args::{ApplyRequest, ConfirmedApply};
use serde::Serialize;
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};
use thiserror::Error;

static CONFIRMATION_NONCE: AtomicU64 = AtomicU64::new(1);

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct AffectedArtifact {
    pub artifact_id: String,
    pub relative_path: PathBuf,
    pub sha256: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ApplySummary {
    pub translated_dir: PathBuf,
    pub game_root: PathBuf,
    pub manifest_path: PathBuf,
    pub affected_files: Vec<AffectedArtifact>,
    pub summary_hash: String,
    pub confirmation_token: Option<String>,
}

impl ApplySummary {
    pub fn new(
        request: ApplyRequest,
        manifest_path: PathBuf,
        affected_files: Vec<AffectedArtifact>,
    ) -> Self {
        let mut summary = Self {
            translated_dir: request.translated_dir,
            game_root: request.game_root,
            manifest_path,
            affected_files,
            summary_hash: String::new(),
            confirmation_token: None,
        };
        summary.summary_hash = summary_hash(&summary);
        summary
    }

    pub fn request(&self) -> ApplyRequest {
        ApplyRequest {
            translated_dir: self.translated_dir.clone(),
            game_root: self.game_root.clone(),
        }
    }

    #[cfg(test)]
    fn for_test(request: ApplyRequest, manifest_path: PathBuf, affected_file_count: usize) -> Self {
        let affected_files = (0..affected_file_count)
            .map(|index| AffectedArtifact {
                artifact_id: format!("test-artifact-{index}"),
                relative_path: PathBuf::from(format!("file-{index}.txt")),
                sha256: format!("hash-{index}"),
            })
            .collect();
        Self::new(request, manifest_path, affected_files)
    }
}

#[derive(Debug, Error, PartialEq, Eq)]
pub enum ConfirmationError {
    #[error("confirmation token was not issued")]
    UnknownToken,
    #[error("confirmation token expired because the summary changed")]
    Expired,
}

#[derive(Debug, Default)]
pub struct ConfirmationStore {
    bindings: BTreeMap<String, String>,
}

impl ConfirmationStore {
    pub fn issue(&mut self, summary: &ApplySummary) -> String {
        let token = opaque_token();
        self.bindings.insert(token.clone(), binding_hash(summary));
        token
    }

    pub fn consume(
        &mut self,
        token: &str,
        summary: &ApplySummary,
    ) -> Result<ConfirmedApply, ConfirmationError> {
        let expected = self
            .bindings
            .remove(token)
            .ok_or(ConfirmationError::UnknownToken)?;
        if expected != binding_hash(summary) {
            return Err(ConfirmationError::Expired);
        }
        Ok(ConfirmedApply::from_confirmation(summary.request()))
    }
}

fn summary_hash(summary: &ApplySummary) -> String {
    #[derive(Serialize)]
    #[serde(rename_all = "camelCase")]
    struct CanonicalSummary<'a> {
        translated_dir: &'a PathBuf,
        game_root: &'a PathBuf,
        manifest_path: &'a PathBuf,
        affected_files: &'a [AffectedArtifact],
    }
    let canonical = CanonicalSummary {
        translated_dir: &summary.translated_dir,
        game_root: &summary.game_root,
        manifest_path: &summary.manifest_path,
        affected_files: &summary.affected_files,
    };
    digest_hex(&serde_json::to_vec(&canonical).expect("canonical apply summary serializes"))
}

fn binding_hash(summary: &ApplySummary) -> String {
    #[derive(Serialize)]
    #[serde(rename_all = "camelCase")]
    struct ConfirmationBinding<'a> {
        destination: &'a PathBuf,
        manifest: &'a PathBuf,
        summary_hash: &'a str,
    }
    let binding = ConfirmationBinding {
        destination: &summary.game_root,
        manifest: &summary.manifest_path,
        summary_hash: &summary.summary_hash,
    };
    digest_hex(&serde_json::to_vec(&binding).expect("canonical confirmation binding serializes"))
}

fn opaque_token() -> String {
    let nonce = CONFIRMATION_NONCE.fetch_add(1, Ordering::Relaxed);
    digest_hex(format!("confirmation:{nonce}:{:?}", std::time::SystemTime::now()).as_bytes())
}

fn digest_hex(bytes: &[u8]) -> String {
    let digest = Sha256::digest(bytes);
    digest.iter().map(|byte| format!("{byte:02x}")).collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::commands::args::ApplyRequest;
    use std::path::PathBuf;

    fn request() -> ApplyRequest {
        ApplyRequest {
            translated_dir: PathBuf::from("C:/Projects/game-1/translated"),
            game_root: PathBuf::from("C:/Games/game-1"),
        }
    }

    #[test]
    fn confirmation_is_bound_to_destination_manifest_and_summary_hash() {
        let mut confirmations = ConfirmationStore::default();
        let summary = ApplySummary::for_test(
            request(),
            PathBuf::from("C:/Projects/game-1/translated/applied_manifest.json"),
            2,
        );
        let token = confirmations.issue(&summary);

        assert!(confirmations.consume(&token, &summary).is_ok());
    }

    #[test]
    fn confirmation_expires_when_destination_manifest_or_summary_changes() {
        let mut confirmations = ConfirmationStore::default();
        let summary = ApplySummary::for_test(
            request(),
            PathBuf::from("C:/Projects/game-1/translated/applied_manifest.json"),
            2,
        );
        let destination_token = confirmations.issue(&summary);
        let manifest_token = confirmations.issue(&summary);
        let changed_destination = ApplySummary::for_test(
            ApplyRequest {
                translated_dir: PathBuf::from("C:/Projects/game-1/translated"),
                game_root: PathBuf::from("C:/Games/another-game"),
            },
            PathBuf::from("C:/Projects/game-1/translated/applied_manifest.json"),
            2,
        );
        let changed_manifest = ApplySummary::for_test(
            request(),
            PathBuf::from("C:/Projects/game-1/translated/other_manifest.json"),
            2,
        );

        assert_eq!(
            confirmations.consume(&destination_token, &changed_destination),
            Err(ConfirmationError::Expired)
        );
        assert_eq!(
            confirmations.consume(&manifest_token, &changed_manifest),
            Err(ConfirmationError::Expired)
        );
    }

    #[test]
    fn confirmation_token_is_one_shot() {
        let mut confirmations = ConfirmationStore::default();
        let summary = ApplySummary::for_test(
            request(),
            PathBuf::from("C:/Projects/game-1/translated/applied_manifest.json"),
            2,
        );
        let token = confirmations.issue(&summary);

        assert!(confirmations.consume(&token, &summary).is_ok());
        assert_eq!(
            confirmations.consume(&token, &summary),
            Err(ConfirmationError::UnknownToken)
        );
    }
}
