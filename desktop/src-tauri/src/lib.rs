pub mod commands;
pub mod confirmation;
pub mod contracts;
pub mod events;
pub mod jobs;
pub mod paths;
pub mod reports;

use tauri::Manager;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_shell::init())
        .setup(|app| {
            app.manage(jobs::supervisor::JobSupervisor::new(std::sync::Arc::new(
                jobs::runner::ShellRunner::new(app.handle().clone()),
            )));
            app.manage(std::sync::Mutex::new(reports::ReportState::default()));
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            commands::start_scan,
            commands::detect_adapter,
            commands::start_translation,
            commands::start_selected_retry,
            commands::start_no_tokens,
            commands::start_low_cost,
            commands::cancel_job,
            commands::load_review,
            commands::prepare_apply,
            commands::confirm_apply,
            commands::apply_translation,
            commands::prepare_restore,
            commands::confirm_restore,
            commands::restore_backup,
            commands::latest_manifest_artifact,
            commands::open_artifact,
            commands::preview_artifact,
            commands::import_tm,
        ])
        .run(tauri::generate_context!())
        .expect("erro ao iniciar TradutorDGames");
}
