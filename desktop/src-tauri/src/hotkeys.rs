use crate::ipc_client::LocalIpcClient;
use crate::window_ctrl::toggle_command_deck;
use tauri::{AppHandle, Emitter, Runtime};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};

/// Binds native OS global hotkeys:
/// - `F9`           -> Instant speech kill-switch (preserves background tasks)
/// - `Ctrl+Shift+J` -> Show/Focus or Hide Command Deck to system tray
pub fn register_global_hotkeys<R: Runtime>(
    app: &AppHandle<R>,
    ipc: Option<LocalIpcClient>,
) -> Result<(), String> {
    let f9_shortcut = Shortcut::new(None, Code::F9);
    let deck_toggle_shortcut =
        Shortcut::new(Some(Modifiers::CONTROL | Modifiers::SHIFT), Code::KeyJ);

    let ipc_for_f9 = ipc.clone();
    let app_for_f9 = app.clone();
    app.global_shortcut()
        .on_shortcut(f9_shortcut, move |_app, _shortcut, event| {
            if event.state() != ShortcutState::Pressed {
                return;
            }
            let _ = app_for_f9.emit("jarvis://f9-interrupt", true);
            if let Some(client) = ipc_for_f9.clone() {
                tauri::async_runtime::spawn(async move {
                    if let Err(err) = client.send_f9_interrupt().await {
                        eprintln!("[J.A.R.V.I.S. Companion] F9 IPC error: {}", err);
                    }
                });
            }
        })
        .map_err(|e| format!("Failed to register global F9 hotkey: {}", e))?;

    let ipc_for_toggle = ipc;
    let app_for_toggle = app.clone();
    app.global_shortcut()
        .on_shortcut(deck_toggle_shortcut, move |_app, _shortcut, event| {
            if event.state() != ShortcutState::Pressed {
                return;
            }
            match toggle_command_deck(&app_for_toggle) {
                Ok(now_visible) => {
                    if let Some(client) = ipc_for_toggle.clone() {
                        tauri::async_runtime::spawn(async move {
                            let _ = client.send_window_toggle(now_visible).await;
                        });
                    }
                }
                Err(err) => eprintln!("[J.A.R.V.I.S. Companion] Toggle error: {}", err),
            }
        })
        .map_err(|e| format!("Failed to register global Ctrl+Shift+J hotkey: {}", e))?;

    Ok(())
}
