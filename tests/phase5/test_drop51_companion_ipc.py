from __future__ import annotations

import asyncio
import json
from pathlib import Path
import tempfile
import time
import unittest

from jarvis_contracts import InterruptSource, VoiceProvider

from backend.bus import EventBus, StreamChannel, register_bus_services
from backend.computer import (
    CompanionIPCBridge,
    IPCAuthenticationError,
    build_signed_ipc_headers,
    register_companion_ipc_service,
)
from backend.kernel import HealthStatus, JarvisKernel, LayerDependencyValidator
from backend.security import register_security_services
from backend.storage import (
    CredentialVault,
    DatabaseManager,
    LocalVectorStore,
    StorageContainer,
    register_storage_services,
)
from backend.voice import (
    AudioOutputChunk,
    BaseTTSProvider,
    VoiceRuntimeConfig,
    VoiceSpeechServices,
    register_speech_services,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
TEST_MASTER_KEY = "jarvis_phase5_drop51_master_key_32bytes!"
TEST_IPC_SECRET = "jarvis_phase5_drop51_local_ipc_secret_32!"


class _SlowStubTTS(BaseTTSProvider):
    provider_type = VoiceProvider.PIPER_LOCAL
    is_cloud = False

    async def is_available(self) -> bool:
        return True

    async def synthesize_segment(
        self, text: str, *, voice_id: str, speaking_rate: float = 1.0
    ) -> tuple[bytes, str]:
        await asyncio.sleep(0.03)
        return text.encode("utf-8"), "audio/pcm"


class TestDrop51CompanionAndIPC(unittest.IsolatedAsyncioTestCase):
    async def _boot_stack(
        self, base_dir: Path
    ) -> tuple[JarvisKernel, StorageContainer, EventBus, VoiceSpeechServices, CompanionIPCBridge]:
        cfg = VoiceRuntimeConfig(
            primary_provider=VoiceProvider.PIPER_LOCAL,
            fallback_provider=VoiceProvider.PIPER_LOCAL,
            piper_voice_model="en_GB-alan-medium",
        )
        kernel = JarvisKernel(repo_root=REPO_ROOT)
        storage = register_storage_services(
            kernel,
            DatabaseManager(f"sqlite:///{base_dir / 'jarvis_core.db'}"),
            CredentialVault(base_dir / "vault.db", TEST_MASTER_KEY),
            LocalVectorStore(base_dir / "vectors.db"),
        )
        bus = register_bus_services(
            kernel, EventBus(local_store_path=base_dir / "streams.db")
        )
        sec = register_security_services(
            kernel, storage, bus, approval_signing_secret="phase5-drop51-secret"
        )
        speech = register_speech_services(
            kernel,
            storage,
            bus,
            sec,
            config=cfg,
            register_default_tts_providers=False,
        )
        speech.tts.register_provider(_SlowStubTTS())
        bridge = register_companion_ipc_service(
            kernel,
            storage,
            bus,
            sec,
            ipc_secret=TEST_IPC_SECRET,
            interruption=speech.interruption,
        )

        boot = await kernel.boot()
        self.assertTrue(boot.succeeded, boot.error)
        snap = await kernel.health_snapshot()
        self.assertEqual(snap.overall_status, HealthStatus.HEALTHY)
        return kernel, storage, bus, speech, bridge

    def test_layer5_computer_passes_7_layer_ast_and_zero_franchise_guard(self) -> None:
        report = LayerDependencyValidator(REPO_ROOT).validate()
        self.assertTrue(report.passed, f"Architecture violations: {report.violations}")

        forbidden = (
            "iron man",
            "iron_man",
            "stark",
            "avengers",
            "ultron",
            "arc reactor",
            "repulsor",
            "mark 85",
            "spotify",
        )
        for directory in (REPO_ROOT / "backend" / "computer", REPO_ROOT / "desktop"):
            for path in directory.rglob("*"):
                if path.is_file() and path.suffix in {".py", ".rs", ".toml", ".json"}:
                    text = path.read_text(encoding="utf-8").lower()
                    for term in forbidden:
                        self.assertNotIn(
                            term,
                            text,
                            f"Forbidden term '{term}' in {path.relative_to(REPO_ROOT)}",
                        )

    def test_tauri_v2_companion_config_and_hotkeys_structure(self) -> None:
        tauri_dir = REPO_ROOT / "desktop" / "src-tauri"
        required = [
            tauri_dir / "Cargo.toml",
            tauri_dir / "build.rs",
            tauri_dir / "tauri.conf.json",
            tauri_dir / "capabilities" / "default.json",
            tauri_dir / "src" / "main.rs",
            tauri_dir / "src" / "lib.rs",
            tauri_dir / "src" / "hotkeys.rs",
            tauri_dir / "src" / "ipc_client.rs",
            tauri_dir / "src" / "window_ctrl.rs",
        ]
        for path in required:
            self.assertTrue(path.is_file(), f"Missing Tauri companion file: {path}")

        conf = json.loads((tauri_dir / "tauri.conf.json").read_text(encoding="utf-8"))
        self.assertEqual(conf["app"]["windows"][0]["backgroundColor"], "#000000")
        self.assertIn("http://127.0.0.1:8000", conf["app"]["security"]["csp"])

        hotkeys_rs = (tauri_dir / "src" / "hotkeys.rs").read_text(encoding="utf-8")
        self.assertIn("Code::F9", hotkeys_rs)
        self.assertIn("Modifiers::CONTROL | Modifiers::SHIFT", hotkeys_rs)
        self.assertIn("Code::KeyJ", hotkeys_rs)

        ipc_rs = (tauri_dir / "src" / "ipc_client.rs").read_text(encoding="utf-8")
        self.assertIn("http://127.0.0.1:", ipc_rs)
        self.assertIn("X-Jarvis-Signature", ipc_rs)
        self.assertIn("/ipc/v1/interrupt/f9", ipc_rs)

    async def test_ipc_security_rejects_remote_bad_sig_stale_ts_and_replayed_nonce(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, storage, _, _, bridge = await self._boot_stack(Path(tmp))
            try:
                payload = {"platform": "windows", "pid": 4321}
                body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
                path = "/ipc/v1/companion/handshake"

                hdrs = build_signed_ipc_headers(
                    secret=TEST_IPC_SECRET, method="POST", path=path, body_bytes=body
                )
                with self.assertRaises(IPCAuthenticationError):
                    await bridge.handle_handshake(
                        client_host="192.168.1.50", headers=hdrs, payload=payload, raw_body=body
                    )

                bad_hdrs = build_signed_ipc_headers(
                    secret="wrong_ipc_secret_for_testing_1234",
                    method="POST",
                    path=path,
                    body_bytes=body,
                )
                with self.assertRaises(IPCAuthenticationError):
                    await bridge.handle_handshake(
                        client_host="127.0.0.1", headers=bad_hdrs, payload=payload, raw_body=body
                    )

                old_hdrs = build_signed_ipc_headers(
                    secret=TEST_IPC_SECRET,
                    method="POST",
                    path=path,
                    body_bytes=body,
                    timestamp=int(time.time()) - 120,
                )
                with self.assertRaises(IPCAuthenticationError):
                    await bridge.handle_handshake(
                        client_host="127.0.0.1", headers=old_hdrs, payload=payload, raw_body=body
                    )

                good_hdrs = build_signed_ipc_headers(
                    secret=TEST_IPC_SECRET, method="POST", path=path, body_bytes=body
                )
                ok_res = await bridge.handle_handshake(
                    client_host="127.0.0.1", headers=good_hdrs, payload=payload, raw_body=body
                )
                self.assertTrue(ok_res.ok)
                self.assertEqual(len(bridge.list_companions()), 1)

                with self.assertRaises(IPCAuthenticationError):
                    await bridge.handle_handshake(
                        client_host="127.0.0.1", headers=good_hdrs, payload=payload, raw_body=body
                    )

                audits = await storage.audit.list_recent(limit=20)
                denied = [a for a in audits if a.outcome == "denied"]
                self.assertEqual(len(denied), 4)
            finally:
                await kernel.shutdown()

    async def test_ipc_f9_kills_streaming_tts_under_50ms_and_handles_window_toggles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, _, bus, speech, bridge = await self._boot_stack(Path(tmp))
            try:
                bg_done = {"ok": False}

                async def _bg_job() -> None:
                    await asyncio.sleep(0.16)
                    bg_done["ok"] = True

                bg = asyncio.create_task(_bg_job())

                async def _sink(_chunk: AudioOutputChunk) -> None:
                    await asyncio.sleep(0.05)

                speech_task = asyncio.create_task(
                    speech.interruption.speak_streaming(
                        "Sentence one begins now. Sentence two streams next. Sentence three must not play.",
                        audio_sink=_sink,
                    )
                )
                await asyncio.sleep(0.09)

                f9_payload = {"hotkey": "F9", "source": "global_f9"}
                f9_body = json.dumps(f9_payload, separators=(",", ":")).encode("utf-8")
                f9_hdrs = build_signed_ipc_headers(
                    secret=TEST_IPC_SECRET,
                    method="POST",
                    path="/ipc/v1/interrupt/f9",
                    body_bytes=f9_body,
                )
                f9_res = await bridge.handle_f9_interrupt(
                    client_host="127.0.0.1",
                    headers=f9_hdrs,
                    payload=f9_payload,
                    raw_body=f9_body,
                )
                tts_res = await speech_task

                self.assertTrue(f9_res.ok)
                self.assertTrue(f9_res.data["was_speaking"])
                self.assertEqual(f9_res.data["source"], InterruptSource.GLOBAL_F9.value)
                self.assertLess(f9_res.handled_latency_ms, 50.0)
                self.assertTrue(tts_res.interrupted)
                self.assertLess(tts_res.chunks_emitted, 3)

                await bg
                self.assertTrue(bg_done["ok"])

                tog_body = b"{}"
                tog_hdrs = build_signed_ipc_headers(
                    secret=TEST_IPC_SECRET,
                    method="POST",
                    path="/ipc/v1/window/toggle",
                    body_bytes=tog_body,
                )
                tog_res = await bridge.handle_deck_toggle(
                    client_host="127.0.0.1", headers=tog_hdrs, payload={}, raw_body=tog_body
                )
                self.assertFalse(tog_res.data["visible"])
                self.assertFalse(bridge.window_visible)

                fs_payload = {"fullscreen": True, "borderless": True}
                fs_body = json.dumps(fs_payload, separators=(",", ":")).encode("utf-8")
                fs_hdrs = build_signed_ipc_headers(
                    secret=TEST_IPC_SECRET,
                    method="POST",
                    path="/ipc/v1/window/fullscreen",
                    body_bytes=fs_body,
                )
                fs_res = await bridge.handle_fullscreen_state(
                    client_host="127.0.0.1",
                    headers=fs_hdrs,
                    payload=fs_payload,
                    raw_body=fs_body,
                )
                self.assertTrue(fs_res.data["fullscreen"])
                self.assertTrue(bridge.window_visible)

                events = await bus.read_stream(StreamChannel.VOICE_EVENTS)
                event_types = {e.event_type for e in events}
                self.assertIn("speech.interrupt", event_types)
                self.assertIn("deck.visibility_toggled", event_types)
                self.assertIn("deck.fullscreen_changed", event_types)
            finally:
                await kernel.shutdown()


if __name__ == "__main__":
    unittest.main()
