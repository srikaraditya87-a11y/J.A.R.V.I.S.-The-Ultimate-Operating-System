pub mod hotkeys;
pub mod ipc_client;
pub mod window_ctrl;

use ipc_client::LocalIpcClient;
use tauri::{
    menu::{Menu, MenuItem},
    tray::TrayIconBuilder,
    AppHandle, Emitter, State,
};
use window_ctrl::{set_borderless_fullscreen, surface_on_wake_or_hover, toggle_command_deck};

pub struct CompanionState {
    pub ipc: Option<LocalIpcClient>,
}

#[tauri::command]
async fn trigger_f9_silence(
    app: AppHandle,
    state: State<'_, CompanionState>,
) -> Result<bool, String> {
    let _ = app.emit("jarvis://f9-interrupt", true);
    if let Some(client) = state.ipc.clone() {
        client.send_f9_interrupt().await?;
    }
    Ok(true)
}

#[tauri::command]
async fn toggle_deck_visibility(
    app: AppHandle,
    state: State<'_, CompanionState>,
) -> Result<bool, String> {
    let visible = toggle_command_deck(&app)?;
    if let Some(client) = state.ipc.clone() {
        let _ = client.send_window_toggle(visible).await;
    }
    Ok(visible)
}

#[tauri::command]
async fn set_home_arrival_fullscreen(
    app: AppHandle,
    state: State<'_, CompanionState>,
    enable: bool,
) -> Result<bool, String> {
    set_borderless_fullscreen(&app, enable)?;
    if let Some(client) = state.ipc.clone() {
        let _ = client.send_fullscreen_state(enable, enable).await;
    }
    Ok(enable)
}

#[tauri::command]
async fn surface_command_deck(
    app: AppHandle,
    state: State<'_, CompanionState>,
    reason: String,
) -> Result<bool, String> {
    surface_on_wake_or_hover(&app, &reason)?;
    if let Some(client) = state.ipc.clone() {
        let _ = client.send_window_toggle(true).await;
    }
    Ok(true)
}

pub fn run() {
    let ipc_client = match LocalIpcClient::from_env() {
        Ok(client) => Some(client),
        Err(err) => {
            eprintln!(
                "[J.A.R.V.I.S. Companion] Running without active backend IPC ({})",
                err
            );
            None
        }
    };

    let ipc_for_setup = ipc_client.clone();

    tauri::Builder::default()
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .manage(CompanionState { ipc: ipc_client })
        .invoke_handler(tauri::generate_handler![
            trigger_f9_silence,
            toggle_deck_visibility,
            set_home_arrival_fullscreen,
            surface_command_deck
        ])
        .setup(move |app| {
            let handle = app.handle().clone();

            hotkeys::register_global_hotkeys(&handle, ipc_for_setup.clone())
                .map_err(|e| std::io::Error::new(std::io::ErrorKind::Other, e))?;

            let toggle_item =
                MenuItem::with_id(app, "toggle_deck", "Show / Hide Command Deck (Ctrl+Shift+J)", true, None::<&str>)?;
            let f9_item =
                MenuItem::with_id(app, "f9_silence", "Instant Silence (F9)", true, None::<&str>)?;
            let fs_item =
                MenuItem::with_id(app, "fullscreen_on", "Borderless Fullscreen", true, None::<&str>)?;
            let quit_item = MenuItem::with_id(app, "quit", "Quit Companion", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&toggle_item, &f9_item, &fs_item, &quit_item])?;

            let ipc_for_tray = ipc_for_setup.clone();
            let _tray = TrayIconBuilder::new()
                .menu(&menu)
                .tooltip("J.A.R.V.I.S. Native Windows Companion")
                .on_menu_event(move |app_handle, event| match event.id.as_ref() {
                    "toggle_deck" => {
                        if let Ok(vis) = toggle_command_deck(app_handle) {
                            if let Some(client) = ipc_for_tray.clone() {
                                tauri::async_runtime::spawn(async move {
                                    let _ = client.send_window_toggle(vis).await;
                                });
                            }
                        }
                    }
                    "f9_silence" => {
                        let _ = app_handle.emit("jarvis://f9-interrupt", true);
                        if let Some(client) = ipc_for_tray.clone() {
                            tauri::async_runtime::spawn(async move {
                                let _ = client.send_f9_interrupt().await;
                            });
                        }
                    }
                    "fullscreen_on" => {
                        if set_borderless_fullscreen(app_handle, true).is_ok() {
                            if let Some(client) = ipc_for_tray.clone() {
                                tauri::async_runtime::spawn(async move {
                                    let _ = client.send_fullscreen_state(true, true).await;
                                });
                            }
                        }
                    }
                    "quit" => {
                        app_handle.exit(0);
                    }
                    _ => {}
                })
                .build(app)?;

            if let Some(client) = ipc_for_setup {
                tauri::async_runtime::spawn(async move {
                    if let Err(err) = client.send_handshake().await {
                        eprintln!("[J.A.R.V.I.S. Companion] Initial handshake deferred: {}", err);
                    }
                });
            }

            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("Failed to launch J.A.R.V.I.S. Native Windows Companion");
}
