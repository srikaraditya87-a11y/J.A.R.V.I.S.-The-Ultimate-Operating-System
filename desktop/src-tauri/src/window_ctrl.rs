use tauri::{AppHandle, Emitter, Manager, Runtime};

/// Toggles Command Deck visibility between foreground focus and hidden system tray.
pub fn toggle_command_deck<R: Runtime>(app: &AppHandle<R>) -> Result<bool, String> {
    let window = app
        .get_webview_window("main")
        .ok_or_else(|| "Main Command Deck window not found.".to_string())?;

    let currently_visible = window.is_visible().unwrap_or(false);
    let currently_minimized = window.is_minimized().unwrap_or(false);

    if currently_visible && !currently_minimized {
        window
            .hide()
            .map_err(|e| format!("Failed to hide Command Deck: {}", e))?;
        let _ = app.emit("jarvis://window-visibility", false);
        Ok(false)
    } else {
        surface_on_wake_or_hover(app, "hotkey_toggle")?;
        Ok(true)
    }
}

/// Immediately unminimises, reveals, and focuses Command Deck on voice wake or cursor hover-peek.
pub fn surface_on_wake_or_hover<R: Runtime>(
    app: &AppHandle<R>,
    reason: &str,
) -> Result<(), String> {
    let window = app
        .get_webview_window("main")
        .ok_or_else(|| "Main Command Deck window not found.".to_string())?;

    let _ = window.unminimize();
    window
        .show()
        .map_err(|e| format!("Failed to reveal Command Deck: {}", e))?;
    let _ = window.set_focus();
    let _ = app.emit("jarvis://window-visibility", true);
    let _ = app.emit("jarvis://auto-surfaced", reason);
    Ok(())
}

/// Switches Command Deck into or out of borderless fullscreen ('Daddy's home' arrival macro).
pub fn set_borderless_fullscreen<R: Runtime>(
    app: &AppHandle<R>,
    enable: bool,
) -> Result<(), String> {
    let window = app
        .get_webview_window("main")
        .ok_or_else(|| "Main Command Deck window not found.".to_string())?;

    let _ = window.unminimize();
    let _ = window.show();
    window
        .set_decorations(!enable)
        .map_err(|e| format!("Failed to toggle window decorations: {}", e))?;
    window
        .set_fullscreen(enable)
        .map_err(|e| format!("Failed to toggle fullscreen state: {}", e))?;
    let _ = window.set_focus();
    let _ = app.emit("jarvis://window-fullscreen", enable);
    Ok(())
}
