use hmac::{Hmac, Mac};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::time::{Duration, SystemTime, UNIX_EPOCH};
use uuid::Uuid;

type HmacSha256 = Hmac<Sha256>;

#[derive(Clone, Debug)]
pub struct LocalIpcClient {
    base_url: String,
    secret: String,
    companion_id: String,
    http: reqwest::Client,
}

impl LocalIpcClient {
    pub fn from_env() -> Result<Self, String> {
        let port = std::env::var("JARVIS_API_PORT").unwrap_or_else(|_| "8000".to_string());
        let base_url = format!("http://127.0.0.1:{}", port);

        let secret = std::env::var("JARVIS_IPC_SECRET")
            .map_err(|_| "JARVIS_IPC_SECRET must be configured in local environment.".to_string())?;
        if secret.trim().len() < 16 {
            return Err("JARVIS_IPC_SECRET must be at least 16 characters.".to_string());
        }

        let companion_id = std::env::var("JARVIS_COMPANION_ID")
            .unwrap_or_else(|_| "win_companion_primary".to_string());

        let http = reqwest::Client::builder()
            .timeout(Duration::from_secs(3))
            .build()
            .map_err(|e| format!("Failed to build local IPC HTTP client: {}", e))?;

        Ok(Self {
            base_url,
            secret: secret.trim().to_string(),
            companion_id,
            http,
        })
    }

    pub fn compute_signature(
        &self,
        method: &str,
        path: &str,
        body_bytes: &[u8],
        timestamp: u64,
        nonce: &str,
    ) -> Result<String, String> {
        let mut body_hasher = Sha256::new();
        body_hasher.update(body_bytes);
        let body_sha256 = hex::encode(body_hasher.finalize());

        let canonical = format!(
            "{}\n{}\n{}\n{}\n{}",
            method.to_uppercase(),
            path,
            timestamp,
            nonce,
            body_sha256
        );

        let mut mac = HmacSha256::new_from_slice(self.secret.as_bytes())
            .map_err(|e| format!("HMAC key init failed: {}", e))?;
        mac.update(canonical.as_bytes());
        Ok(hex::encode(mac.finalize().into_bytes()))
    }

    pub async fn post_signed(&self, path: &str, payload: &Value) -> Result<Value, String> {
        let body_str = serde_json::to_string(payload)
            .map_err(|e| format!("JSON serialize error: {}", e))?;
        let body_bytes = body_str.as_bytes();

        let timestamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_err(|e| format!("System clock error: {}", e))?
            .as_secs();
        let nonce = Uuid::new_v4().simple().to_string();
        let signature = self.compute_signature("POST", path, body_bytes, timestamp, &nonce)?;

        let url = format!("{}{}", self.base_url, path);
        let resp = self
            .http
            .post(&url)
            .header("Content-Type", "application/json")
            .header("X-Jarvis-Timestamp", timestamp.to_string())
            .header("X-Jarvis-Nonce", nonce)
            .header("X-Jarvis-Signature", signature)
            .header("X-Jarvis-Companion-Id", &self.companion_id)
            .body(body_str)
            .send()
            .await
            .map_err(|e| format!("IPC transport error to {}: {}", path, e))?;

        if !resp.status().is_success() {
            let status = resp.status();
            let detail = resp.text().await.unwrap_or_default();
            return Err(format!("IPC {} rejected with {}: {}", path, status, detail));
        }

        resp.json::<Value>()
            .await
            .map_err(|e| format!("Invalid IPC JSON response: {}", e))
    }

    pub async fn send_handshake(&self) -> Result<Value, String> {
        let payload = json!({
            "platform": std::env::consts::OS,
            "app_version": env!("CARGO_PKG_VERSION"),
            "pid": std::process::id(),
            "capabilities": [
                "global_f9_hook",
                "global_ctrl_shift_j_toggle",
                "borderless_fullscreen",
                "system_tray"
            ]
        });
        self.post_signed("/ipc/v1/companion/handshake", &payload).await
    }

    pub async fn send_f9_interrupt(&self) -> Result<Value, String> {
        let payload = json!({ "hotkey": "F9", "source": "global_f9" });
        self.post_signed("/ipc/v1/interrupt/f9", &payload).await
    }

    pub async fn send_window_toggle(&self, visible: bool) -> Result<Value, String> {
        let payload = json!({ "visible": visible, "hotkey": "Ctrl+Shift+J" });
        self.post_signed("/ipc/v1/window/toggle", &payload).await
    }

    pub async fn send_fullscreen_state(&self, fullscreen: bool, borderless: bool) -> Result<Value, String> {
        let payload = json!({ "fullscreen": fullscreen, "borderless": borderless });
        self.post_signed("/ipc/v1/window/fullscreen", &payload).await
    }
}
