use crate::contracts::{ScanOptions, ScanRequest, TranslationRequest};
use serde::{Deserialize, Serialize};
use std::ffi::OsString;
use std::path::PathBuf;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SidecarProgram {
    Extractor,
    Translator,
}

impl SidecarProgram {
    pub const fn runtime_name(self) -> &'static str {
        match self {
            Self::Extractor => "extract_non_english_text",
            Self::Translator => "translate_game_text",
        }
    }

    pub fn development_binary_path(self, target_triple: &str) -> PathBuf {
        PathBuf::from("binaries").join(format!("{}-{target_triple}.exe", self.runtime_name()))
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SidecarCommand {
    pub program: SidecarProgram,
    pub args: Vec<OsString>,
    pub required_artifact_kinds: Vec<&'static str>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ScanBuildOptions {
    pub extensions: Vec<OsString>,
    pub context: u32,
    pub batch_size: u32,
    pub dedupe: bool,
    pub skip_plugin_js: bool,
}

impl Default for ScanBuildOptions {
    fn default() -> Self {
        Self {
            extensions: Vec::new(),
            context: 180,
            batch_size: 500,
            dedupe: false,
            skip_plugin_js: false,
        }
    }
}

impl From<&ScanOptions> for ScanBuildOptions {
    fn from(options: &ScanOptions) -> Self {
        Self {
            extensions: options.extensions.iter().map(OsString::from).collect(),
            context: options.context,
            batch_size: options.batch_size,
            dedupe: options.dedupe,
            skip_plugin_js: options.skip_plugin_js,
        }
    }
}

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct TranslationBuildOptions {
    pub game_tm: Option<PathBuf>,
    pub global_tm: Option<PathBuf>,
    pub engine_url: Option<String>,
    pub engine_model: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct RetryRequest {
    pub scan_jsonl: PathBuf,
    pub output_dir: PathBuf,
    pub item_ids: Vec<String>,
    pub chunk_size: u8,
    pub force_engine: bool,
    pub game_tm: Option<PathBuf>,
    pub global_tm: Option<PathBuf>,
    pub engine_url: Option<String>,
    pub engine_model: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ReapplyRequest {
    pub scan_jsonl: PathBuf,
    pub output_dir: PathBuf,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct NoTokensRequest {
    pub scan_jsonl: PathBuf,
    pub output_dir: PathBuf,
    pub engine_name: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct LowCostRequest {
    pub scan_jsonl: PathBuf,
    pub output_dir: PathBuf,
    pub chunk_size: u8,
    pub threshold: u32,
    pub engine_url: Option<String>,
    pub engine_model: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct ApplyRequest {
    pub translated_dir: PathBuf,
    pub game_root: PathBuf,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ConfirmedApply {
    request: ApplyRequest,
    approved_snapshot_manifest: PathBuf,
    approved_snapshot_hash: String,
}

impl ConfirmedApply {
    pub(crate) fn from_sealed_snapshot(
        request: ApplyRequest,
        manifest: PathBuf,
        manifest_sha256: String,
    ) -> Self {
        Self {
            request,
            approved_snapshot_manifest: manifest,
            approved_snapshot_hash: manifest_sha256,
        }
    }

    #[cfg(test)]
    fn for_test(request: ApplyRequest) -> Self {
        Self::from_sealed_snapshot(
            request,
            PathBuf::from("C:/Projetos/approved-snapshot.json"),
            "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa".into(),
        )
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
#[serde(deny_unknown_fields)]
pub struct RestoreRequest {
    /// Sealed restore authority created by Rust after confirmation.
    pub manifest: PathBuf,
    pub manifest_sha256: String,
    /// Registered audit manifest updated by the sidecar after restore.
    pub audit_manifest: PathBuf,
}

pub fn build_scan_args(request: &ScanRequest, options: &ScanBuildOptions) -> SidecarCommand {
    let mut args = request
        .roots
        .iter()
        .map(|path| path.as_os_str().to_owned())
        .collect::<Vec<_>>();
    push_path(&mut args, "--out", &request.output_base);
    push_number(&mut args, "--max-file-mb", request.max_file_mb);
    push_number(&mut args, "--context", options.context);
    push_number(&mut args, "--batch-size", options.batch_size);
    for extension in &options.extensions {
        push_value(&mut args, "--include-ext", extension.clone());
    }
    if options.dedupe {
        args.push(OsString::from("--dedupe"));
    }
    if options.skip_plugin_js {
        args.push(OsString::from("--skip-plugin-js"));
    }
    events_jsonl(&mut args);
    command(SidecarProgram::Extractor, args, &["scanJsonl"])
}

/// Adapter discovery has one declared, read-only sidecar mode. It intentionally does not
/// accept frontend-provided switches or emit job events because it produces no artifacts.
pub fn build_detect_adapter_args(root: &std::path::Path) -> SidecarCommand {
    command(
        SidecarProgram::Extractor,
        vec![
            root.as_os_str().to_owned(),
            OsString::from("--detect-adapter"),
        ],
        &[],
    )
}

/// Model discovery has one declared, read-only sidecar mode. Like adapter detection it
/// accepts no frontend-provided switches beyond the engine URL and emits no job events,
/// because it produces no artifacts.
pub fn build_discover_models_args(engine_url: Option<&str>) -> SidecarCommand {
    let mut args = vec![OsString::from("discover-models")];
    if let Some(engine_url) = engine_url {
        args.push(OsString::from("--engine-url"));
        args.push(OsString::from(engine_url));
    }
    command(SidecarProgram::Translator, args, &[])
}

pub fn build_translation_args(
    request: &TranslationRequest,
    options: &TranslationBuildOptions,
) -> SidecarCommand {
    let mut args = vec![request.scan_jsonl.as_os_str().to_owned()];
    push_path(&mut args, "--out-dir", &request.output_dir);
    push_number(&mut args, "--chunk-size", request.chunk_size);
    append_translation_options(&mut args, options);
    events_jsonl(&mut args);
    command(
        SidecarProgram::Translator,
        args,
        &["translationCsv", "translationReport"],
    )
}

pub fn build_retry_args(request: &RetryRequest) -> SidecarCommand {
    let mut args = os_args(&["retry", "--scan"]);
    args.push(request.scan_jsonl.as_os_str().to_owned());
    push_path(&mut args, "--out-dir", &request.output_dir);
    push_value(
        &mut args,
        "--item-ids",
        OsString::from(request.item_ids.join(",")),
    );
    if request.force_engine {
        args.push(OsString::from("--force-engine"));
    }
    push_number(&mut args, "--chunk-size", request.chunk_size);
    append_translation_options(
        &mut args,
        &TranslationBuildOptions {
            game_tm: request.game_tm.clone(),
            global_tm: request.global_tm.clone(),
            engine_url: request.engine_url.clone(),
            engine_model: request.engine_model.clone(),
        },
    );
    events_jsonl(&mut args);
    command(
        SidecarProgram::Translator,
        args,
        &["translationCsv", "translationReport"],
    )
}

pub fn build_reapply_args(request: &ReapplyRequest) -> SidecarCommand {
    let mut args = os_args(&["reapply", "--scan"]);
    args.push(request.scan_jsonl.as_os_str().to_owned());
    push_path(&mut args, "--out-dir", &request.output_dir);
    events_jsonl(&mut args);
    command(
        SidecarProgram::Translator,
        args,
        &["translationCsv", "translationReport"],
    )
}

pub fn build_no_tokens_args(request: &NoTokensRequest) -> SidecarCommand {
    let mut args = os_args(&["no-tokens", "--scan"]);
    args.push(request.scan_jsonl.as_os_str().to_owned());
    push_path(&mut args, "--out-dir", &request.output_dir);
    push_value(
        &mut args,
        "--engine-name",
        OsString::from(&request.engine_name),
    );
    events_jsonl(&mut args);
    command(
        SidecarProgram::Translator,
        args,
        &["noTokensCsv", "pendingReport"],
    )
}

pub fn build_low_cost_args(request: &LowCostRequest) -> SidecarCommand {
    let mut args = os_args(&["low-cost", "--scan"]);
    args.push(request.scan_jsonl.as_os_str().to_owned());
    push_path(&mut args, "--out-dir", &request.output_dir);
    push_number(&mut args, "--chunk-size", request.chunk_size);
    push_number(&mut args, "--threshold", request.threshold);
    if let Some(engine_url) = &request.engine_url {
        push_value(&mut args, "--engine-url", OsString::from(engine_url));
    }
    if let Some(engine_model) = &request.engine_model {
        push_value(&mut args, "--engine-model", OsString::from(engine_model));
    }
    events_jsonl(&mut args);
    command(
        SidecarProgram::Translator,
        args,
        &["lowCostCsv", "lowCostReport"],
    )
}

pub fn build_apply_args(confirmed: &ConfirmedApply) -> SidecarCommand {
    let mut args = os_args(&["apply"]);
    push_path(
        &mut args,
        "--translated-dir",
        &confirmed.request.translated_dir,
    );
    push_path(&mut args, "--game-root", &confirmed.request.game_root);
    push_path(
        &mut args,
        "--approved-snapshot-manifest",
        &confirmed.approved_snapshot_manifest,
    );
    push_value(
        &mut args,
        "--approved-snapshot-hash",
        OsString::from(&confirmed.approved_snapshot_hash),
    );
    args.push(OsString::from("--i-approve-write-game-files"));
    events_jsonl(&mut args);
    command(SidecarProgram::Translator, args, &["appliedManifest"])
}

pub fn build_restore_args(request: &RestoreRequest) -> SidecarCommand {
    let mut args = os_args(&["restore"]);
    push_path(&mut args, "--manifest", &request.audit_manifest);
    push_path(&mut args, "--approved-snapshot-manifest", &request.manifest);
    push_value(
        &mut args,
        "--approved-snapshot-hash",
        OsString::from(&request.manifest_sha256),
    );
    events_jsonl(&mut args);
    command(SidecarProgram::Translator, args, &["restoreManifest"])
}

pub fn with_managed_translation_memory(
    mut command: SidecarCommand,
    global_tm: &std::path::Path,
    sqlite_tm: &std::path::Path,
) -> SidecarCommand {
    let mut filtered = Vec::with_capacity(command.args.len() + 4);
    let mut arguments = command.args.into_iter();
    while let Some(argument) = arguments.next() {
        if argument == "--tm" || argument == "--tm-global" || argument == "--tm-db" {
            let _ = arguments.next();
        } else {
            filtered.push(argument);
        }
    }
    let events_position = filtered
        .iter()
        .position(|argument| argument == "--events-jsonl")
        .unwrap_or(filtered.len());
    filtered.splice(
        events_position..events_position,
        [
            OsString::from("--tm-global"),
            global_tm.as_os_str().to_owned(),
            OsString::from("--tm-db"),
            sqlite_tm.as_os_str().to_owned(),
        ],
    );
    command.args = filtered;
    command
}

fn command(
    program: SidecarProgram,
    args: Vec<OsString>,
    required_artifact_kinds: &[&'static str],
) -> SidecarCommand {
    SidecarCommand {
        program,
        args,
        required_artifact_kinds: required_artifact_kinds.to_vec(),
    }
}

fn append_translation_options(args: &mut Vec<OsString>, options: &TranslationBuildOptions) {
    append_memories(
        args,
        options.game_tm.as_deref(),
        options.global_tm.as_deref(),
    );
    if let Some(engine_url) = &options.engine_url {
        push_value(args, "--engine-url", OsString::from(engine_url));
    }
    if let Some(engine_model) = &options.engine_model {
        push_value(args, "--engine-model", OsString::from(engine_model));
    }
}

fn append_memories(
    args: &mut Vec<OsString>,
    game_tm: Option<&std::path::Path>,
    global_tm: Option<&std::path::Path>,
) {
    if let Some(game_tm) = game_tm {
        push_path(args, "--tm", game_tm);
    }
    if let Some(global_tm) = global_tm {
        push_path(args, "--tm-global", global_tm);
    }
}

fn events_jsonl(args: &mut Vec<OsString>) {
    args.push(OsString::from("--events-jsonl"));
}

fn push_path(args: &mut Vec<OsString>, name: &str, path: &std::path::Path) {
    push_value(args, name, path.as_os_str().to_owned());
}

fn push_number(args: &mut Vec<OsString>, name: &str, value: impl ToString) {
    push_value(args, name, OsString::from(value.to_string()));
}

fn push_value(args: &mut Vec<OsString>, name: &str, value: OsString) {
    args.push(OsString::from(name));
    args.push(value);
}

fn os_args(values: &[&str]) -> Vec<OsString> {
    values.iter().map(OsString::from).collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::contracts::Operation;
    use std::ffi::OsString;
    use std::path::PathBuf;

    fn os(values: &[&str]) -> Vec<OsString> {
        values.iter().map(OsString::from).collect()
    }

    #[test]
    fn builds_scan_arguments_with_repeated_extensions() {
        let request = ScanRequest {
            roots: vec![PathBuf::from("C:/Jogos/日本語")],
            output_base: PathBuf::from("C:/Projetos/scan"),
            max_file_mb: 64,
            scan_options: Default::default(),
        };
        let command = build_scan_args(
            &request,
            &ScanBuildOptions {
                extensions: os(&[".dat", ".bin"]),
                context: 240,
                batch_size: 200,
                dedupe: true,
                skip_plugin_js: true,
            },
        );

        assert_eq!(command.program, SidecarProgram::Extractor);
        assert_eq!(command.program.runtime_name(), "extract_non_english_text");
        assert_eq!(
            command
                .program
                .development_binary_path("x86_64-pc-windows-msvc"),
            PathBuf::from("binaries/extract_non_english_text-x86_64-pc-windows-msvc.exe")
        );
        assert_eq!(
            command.args,
            os(&[
                "C:/Jogos/日本語",
                "--out",
                "C:/Projetos/scan",
                "--max-file-mb",
                "64",
                "--context",
                "240",
                "--batch-size",
                "200",
                "--include-ext",
                ".dat",
                "--include-ext",
                ".bin",
                "--dedupe",
                "--skip-plugin-js",
                "--events-jsonl",
            ])
        );
    }

    #[test]
    fn builds_the_declared_read_only_adapter_detection_command() {
        let command = build_detect_adapter_args(&PathBuf::from("C:/Jogos/Example"));

        assert_eq!(command.program, SidecarProgram::Extractor);
        assert_eq!(command.args, os(&["C:/Jogos/Example", "--detect-adapter"]));
        assert!(command.required_artifact_kinds.is_empty());
        assert!(!command
            .args
            .iter()
            .any(|argument| argument == "--events-jsonl"));
    }

    #[test]
    fn builds_full_translation_with_game_and_global_memory() {
        let request = translation_request(Operation::Translate);
        let command = build_translation_args(
            &request,
            &TranslationBuildOptions {
                game_tm: Some(PathBuf::from("C:/TM/game.jsonl")),
                global_tm: Some(PathBuf::from("C:/TM/global.jsonl")),
                engine_url: Some("http://127.0.0.1:11434/v1".into()),
                engine_model: Some("qwen".into()),
            },
        );

        assert_eq!(command.program, SidecarProgram::Translator);
        assert_eq!(command.program.runtime_name(), "translate_game_text");
        assert_eq!(
            command
                .program
                .development_binary_path("x86_64-pc-windows-msvc"),
            PathBuf::from("binaries/translate_game_text-x86_64-pc-windows-msvc.exe")
        );
        assert_eq!(
            command.required_artifact_kinds,
            vec!["translationCsv", "translationReport"]
        );
        assert_eq!(
            command.args,
            os(&[
                "C:/Projetos/scan.jsonl",
                "--out-dir",
                "C:/Projetos/translated",
                "--chunk-size",
                "8",
                "--tm",
                "C:/TM/game.jsonl",
                "--tm-global",
                "C:/TM/global.jsonl",
                "--engine-url",
                "http://127.0.0.1:11434/v1",
                "--engine-model",
                "qwen",
                "--events-jsonl",
            ])
        );
    }

    #[test]
    fn builds_retry_with_conditional_force_engine_and_memories() {
        let command = build_retry_args(&RetryRequest {
            scan_jsonl: PathBuf::from("C:/Projetos/scan.jsonl"),
            output_dir: PathBuf::from("C:/Projetos/translated"),
            item_ids: vec!["T0002".into(), "T0001".into()],
            chunk_size: 4,
            force_engine: true,
            game_tm: Some(PathBuf::from("C:/TM/game.jsonl")),
            global_tm: Some(PathBuf::from("C:/TM/global.jsonl")),
            engine_url: Some("http://ollama/v1".into()),
            engine_model: Some("model".into()),
        });

        assert_eq!(
            command.args,
            os(&[
                "retry",
                "--scan",
                "C:/Projetos/scan.jsonl",
                "--out-dir",
                "C:/Projetos/translated",
                "--item-ids",
                "T0002,T0001",
                "--force-engine",
                "--chunk-size",
                "4",
                "--tm",
                "C:/TM/game.jsonl",
                "--tm-global",
                "C:/TM/global.jsonl",
                "--engine-url",
                "http://ollama/v1",
                "--engine-model",
                "model",
                "--events-jsonl",
            ])
        );
        assert_eq!(
            command.required_artifact_kinds,
            vec!["translationCsv", "translationReport"]
        );
    }

    #[test]
    fn builds_no_tokens_and_low_cost_only_with_their_allowed_options() {
        let no_tokens = build_no_tokens_args(&NoTokensRequest {
            scan_jsonl: PathBuf::from("C:/Projetos/scan.jsonl"),
            output_dir: PathBuf::from("C:/Projetos/no-tokens"),
            engine_name: "rpg-maker".into(),
        });
        assert_eq!(
            no_tokens.args,
            os(&[
                "no-tokens",
                "--scan",
                "C:/Projetos/scan.jsonl",
                "--out-dir",
                "C:/Projetos/no-tokens",
                "--engine-name",
                "rpg-maker",
                "--events-jsonl",
            ])
        );
        let low_cost = build_low_cost_args(&LowCostRequest {
            scan_jsonl: PathBuf::from("C:/Projetos/scan.jsonl"),
            output_dir: PathBuf::from("C:/Projetos/low-cost"),
            chunk_size: 3,
            threshold: 7,
            engine_url: None,
            engine_model: Some("cheap".into()),
        });
        assert_eq!(
            low_cost.args,
            os(&[
                "low-cost",
                "--scan",
                "C:/Projetos/scan.jsonl",
                "--out-dir",
                "C:/Projetos/low-cost",
                "--chunk-size",
                "3",
                "--threshold",
                "7",
                "--engine-model",
                "cheap",
                "--events-jsonl",
            ])
        );
        assert_eq!(
            low_cost.required_artifact_kinds,
            vec!["lowCostCsv", "lowCostReport"]
        );
    }

    #[test]
    fn translation_ipc_requests_reject_frontend_memory_paths() {
        let no_tokens = serde_json::from_value::<NoTokensRequest>(serde_json::json!({
            "scanJsonl": "C:/Projetos/scan.jsonl",
            "outputDir": "C:/Projetos/no-tokens",
            "engineName": "rpg-maker",
            "gameTm": "C:/frontend-controlled/game.jsonl"
        }));
        let low_cost = serde_json::from_value::<LowCostRequest>(serde_json::json!({
            "scanJsonl": "C:/Projetos/scan.jsonl",
            "outputDir": "C:/Projetos/low-cost",
            "chunkSize": 3,
            "threshold": 7,
            "globalTm": "C:/frontend-controlled/global.jsonl"
        }));

        assert!(no_tokens.is_err());
        assert!(low_cost.is_err());
    }

    #[test]
    fn app_managed_memory_replaces_free_global_path_and_supplies_sqlite_index() {
        let command = build_retry_args(&RetryRequest {
            scan_jsonl: PathBuf::from("C:/Projetos/scan.jsonl"),
            output_dir: PathBuf::from("C:/Projetos/translated"),
            item_ids: vec!["T0001".into()],
            chunk_size: 4,
            force_engine: false,
            game_tm: Some(PathBuf::from("C:/Projetos/game.jsonl")),
            global_tm: Some(PathBuf::from("C:/frontend-controlled/global.jsonl")),
            engine_url: None,
            engine_model: None,
        });

        let managed = with_managed_translation_memory(
            command,
            &PathBuf::from("C:/AppData/TradutorDGames/translation-memory/global.jsonl"),
            &PathBuf::from("C:/AppData/TradutorDGames/translation-memory/tm.sqlite"),
        );

        assert_eq!(
            managed.args,
            os(&[
                "retry",
                "--scan",
                "C:/Projetos/scan.jsonl",
                "--out-dir",
                "C:/Projetos/translated",
                "--item-ids",
                "T0001",
                "--chunk-size",
                "4",
                "--tm-global",
                "C:/AppData/TradutorDGames/translation-memory/global.jsonl",
                "--tm-db",
                "C:/AppData/TradutorDGames/translation-memory/tm.sqlite",
                "--events-jsonl",
            ])
        );
        assert!(!managed
            .args
            .iter()
            .any(|argument| argument == "C:/frontend-controlled/global.jsonl"));
        assert!(!managed
            .args
            .iter()
            .any(|argument| argument == "C:/Projetos/game.jsonl"));
    }

    #[test]
    fn only_a_sealed_confirmation_can_add_the_apply_approval_flag() {
        let request = ApplyRequest {
            translated_dir: PathBuf::from("C:/Projetos/translated"),
            game_root: PathBuf::from("C:/Jogos/game"),
        };
        let payload = serde_json::to_value(&request).expect("serialize apply request");
        assert!(payload.get("iApproveWriteGameFiles").is_none());

        let command = build_apply_args(&ConfirmedApply::for_test(request));
        assert_eq!(
            command.args,
            os(&[
                "apply",
                "--translated-dir",
                "C:/Projetos/translated",
                "--game-root",
                "C:/Jogos/game",
                "--approved-snapshot-manifest",
                "C:/Projetos/approved-snapshot.json",
                "--approved-snapshot-hash",
                "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                "--i-approve-write-game-files",
                "--events-jsonl",
            ])
        );
    }

    #[test]
    fn builds_restore_without_frontend_arguments() {
        let command = build_restore_args(&RestoreRequest {
            manifest: PathBuf::from("C:/Projetos/restore-snapshot.json"),
            manifest_sha256: "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
                .into(),
            audit_manifest: PathBuf::from("C:/Projetos/translated/applied_manifest.json"),
        });
        assert_eq!(
            command.args,
            os(&[
                "restore",
                "--manifest",
                "C:/Projetos/translated/applied_manifest.json",
                "--approved-snapshot-manifest",
                "C:/Projetos/restore-snapshot.json",
                "--approved-snapshot-hash",
                "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
                "--events-jsonl"
            ])
        );
    }

    fn translation_request(mode: Operation) -> TranslationRequest {
        TranslationRequest {
            scan_jsonl: PathBuf::from("C:/Projetos/scan.jsonl"),
            output_dir: PathBuf::from("C:/Projetos/translated"),
            mode,
            chunk_size: 8,
            engine_url: None,
            engine_model: None,
        }
    }
}
