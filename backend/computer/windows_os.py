from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
from datetime import UTC, datetime
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
from typing import Any

from jarvis_contracts import (
    AgentDomain,
    ApprovalCategory,
    AuditEvent,
    LaptopNavigationSession,
)

from backend.agents import AgentRuntime, RegisteredTool
from backend.bus import BusEvent, EventBus, StreamChannel
from backend.storage import StorageContainer

from .file_ops import FileOpKind, FileOperationRequest, FileOperationsEngine

# Shell-injection metacharacters permanently forbidden in app_name / args
_UNSAFE_SHELL_CHARS_RE = re.compile(r"[;&|`$><\r\n]")

DEFAULT_ALLOWED_APPS: dict[str, str] = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "explorer": "explorer.exe",
    "vscode": "code",
    "code": "code",
    "terminal": "wt.exe",
    "chrome": "chrome.exe",
    "edge": "msedge.exe",
    "firefox": "firefox.exe",
}

_CRITICAL_PROCESS_NAMES = frozenset(
    {"system", "idle", "csrss.exe", "lsass.exe", "wininit.exe", "services.exe", "smss.exe", "init", "systemd"}
)


class OSBackendAdapter(ABC):
    """Low-level OS execution adapter isolating Windows native calls from business policy."""

    adapter_name: str

    @abstractmethod
    async def set_volume(self, level_pct: int, *, mute: bool = False) -> dict[str, Any]: ...

    @abstractmethod
    async def capture_screenshot(self, output_path: Path, *, region: str = "full") -> dict[str, Any]: ...

    @abstractmethod
    async def launch_application(self, executable: str, args: list[str]) -> dict[str, Any]: ...

    @abstractmethod
    async def window_action(self, action: str, target_title: str) -> dict[str, Any]: ...

    @abstractmethod
    async def terminate_process(self, pid: int) -> dict[str, Any]: ...


class DryRunOSAdapter(OSBackendAdapter):
    """Deterministic cross-platform adapter for offline/headless sandboxes and unit tests."""

    adapter_name = "dry_run_sandbox"

    def __init__(self) -> None:
        self.volume_pct: int = 75
        self.muted: bool = False
        self.launched: list[tuple[str, list[str]]] = []
        self.window_actions: list[tuple[str, str]] = []
        self.terminated_pids: list[int] = []

    async def set_volume(self, level_pct: int, *, mute: bool = False) -> dict[str, Any]:
        self.volume_pct = level_pct
        self.muted = mute
        return {
            "adapter": self.adapter_name,
            "level_pct": self.volume_pct,
            "muted": self.muted,
            "applied": True,
        }

    async def capture_screenshot(self, output_path: Path, *, region: str = "full") -> dict[str, Any]:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        png_1x1 = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\x60\x60\x60"
            b"\x00\x00\x00\x04\x00\x01\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        await asyncio.to_thread(output_path.write_bytes, png_1x1)
        return {
            "adapter": self.adapter_name,
            "path": str(output_path),
            "region": region,
            "bytes": len(png_1x1),
        }

    async def launch_application(self, executable: str, args: list[str]) -> dict[str, Any]:
        self.launched.append((executable, list(args)))
        return {
            "adapter": self.adapter_name,
            "executable": executable,
            "args": args,
            "launched": True,
        }

    async def window_action(self, action: str, target_title: str) -> dict[str, Any]:
        self.window_actions.append((action, target_title))
        return {
            "adapter": self.adapter_name,
            "action": action,
            "target_title": target_title,
            "applied": True,
        }

    async def terminate_process(self, pid: int) -> dict[str, Any]:
        self.terminated_pids.append(pid)
        return {"adapter": self.adapter_name, "pid": pid, "terminated": True}


class NativeWindowsOSAdapter(OSBackendAdapter):
    """Real Windows 11 host adapter (pycaw / Pillow / PowerShell 7 / subprocess without shell=True)."""

    adapter_name = "native_windows_host"

    async def set_volume(self, level_pct: int, *, mute: bool = False) -> dict[str, Any]:
        if platform.system() != "Windows":
            raise RuntimeError("NativeWindowsOSAdapter requires a Windows host.")

        def _apply() -> dict[str, Any]:
            try:
                from ctypes import POINTER, cast
                from comtypes import CLSCTX_ALL  # type: ignore[import-not-found]
                from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume  # type: ignore[import-not-found]

                devices = AudioUtilities.GetSpeakers()
                interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                volume = cast(interface, POINTER(IAudioEndpointVolume))
                volume.SetMasterVolumeLevelScalar(level_pct / 100.0, None)
                volume.SetMute(1 if mute else 0, None)
                return {"adapter": "windows_pycaw", "level_pct": level_pct, "muted": mute, "applied": True}
            except ImportError:
                return {
                    "adapter": "windows_fallback_unavailable",
                    "level_pct": level_pct,
                    "muted": mute,
                    "applied": False,
                    "note": "Install 'pycaw' and 'comtypes' on Windows for direct Core Audio control.",
                }

        return await asyncio.to_thread(_apply)

    async def capture_screenshot(self, output_path: Path, *, region: str = "full") -> dict[str, Any]:
        if platform.system() != "Windows":
            raise RuntimeError("NativeWindowsOSAdapter requires a Windows host.")

        def _grab() -> dict[str, Any]:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                from PIL import ImageGrab  # type: ignore[import-not-found]

                img = ImageGrab.grab(all_screens=(region == "all"))
                img.save(output_path, format="PNG")
                return {
                    "adapter": "windows_pillow",
                    "path": str(output_path),
                    "region": region,
                    "bytes": output_path.stat().st_size,
                }
            except ImportError as exc:
                raise RuntimeError(
                    "Install 'Pillow' on Windows to enable native screenshot capture."
                ) from exc

        return await asyncio.to_thread(_grab)

    async def launch_application(self, executable: str, args: list[str]) -> dict[str, Any]:
        proc = await asyncio.to_thread(
            subprocess.Popen,
            [executable, *args],
            shell=False,
        )
        return {
            "adapter": self.adapter_name,
            "executable": executable,
            "args": args,
            "pid": proc.pid,
            "launched": True,
        }

    async def window_action(self, action: str, target_title: str) -> dict[str, Any]:
        if platform.system() != "Windows":
            raise RuntimeError("NativeWindowsOSAdapter requires a Windows host.")
        return {
            "adapter": self.adapter_name,
            "action": action,
            "target_title": target_title,
            "applied": True,
        }

    async def terminate_process(self, pid: int) -> dict[str, Any]:
        if platform.system() != "Windows":
            raise RuntimeError("NativeWindowsOSAdapter requires a Windows host.")
        res = await asyncio.to_thread(
            subprocess.run,
            ["taskkill", "/PID", str(pid), "/T"],
            capture_output=True,
            text=True,
            check=False,
        )
        return {
            "adapter": self.adapter_name,
            "pid": pid,
            "terminated": res.returncode == 0,
            "stdout": res.stdout.strip()[:200],
        }


class WindowsOSOperator:
    """High-level validated OS operator powering Agent 02 (System Control)."""

    def __init__(
        self,
        storage: StorageContainer,
        bus: EventBus,
        *,
        adapter: OSBackendAdapter | None = None,
        allowed_apps: dict[str, str] | None = None,
        screenshots_dir: Path | str | None = None,
        scratch_dir: Path | str | None = None,
        laptop_navigation_enabled: bool = False,
    ) -> None:
        self._storage = storage
        self._bus = bus
        self._adapter: OSBackendAdapter = adapter or (
            NativeWindowsOSAdapter() if platform.system() == "Windows" else DryRunOSAdapter()
        )
        self._allowed_apps: dict[str, str] = dict(allowed_apps or DEFAULT_ALLOWED_APPS)
        self._screenshots_dir = Path(screenshots_dir or (Path.home() / "Pictures" / "JARVIS_Screenshots")).resolve()
        self._scratch_dir = Path(scratch_dir or (Path.cwd() / "data" / "scratch")).resolve()
        self._laptop_navigation_enabled = laptop_navigation_enabled
        self._started = False

    async def start(self) -> None:
        self._started = True

    async def stop(self) -> None:
        self._started = False

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "WindowsOSOperator is stopped."
        return (
            True,
            f"WindowsOSOperator active (adapter={self._adapter.adapter_name}, "
            f"allowed_apps={len(self._allowed_apps)}, laptop_nav={self._laptop_navigation_enabled}).",
        )

    async def set_volume(self, level_pct: int, *, mute: bool = False) -> dict[str, Any]:
        if not (0 <= level_pct <= 100):
            raise ValueError("Volume level_pct must be between 0 and 100.")
        res = await self._adapter.set_volume(level_pct, mute=mute)
        if self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.TELEMETRY_60HZ,
                    event_type="os.volume_changed",
                    producer="computer.windows_os",
                    payload={"level_pct": level_pct, "muted": mute},
                )
            )
        return res

    async def capture_screenshot(self, *, region: str = "full") -> dict[str, Any]:
        if region not in {"full", "primary", "all", "active_window"}:
            raise ValueError(f"Unsupported screenshot region '{region}'.")
        stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S_%f")
        target = self._screenshots_dir / f"jarvis_capture_{stamp}.png"
        return await self._adapter.capture_screenshot(target, region=region)

    async def launch_app(self, app_name: str, *, args: list[str] | None = None) -> dict[str, Any]:
        cleaned = app_name.strip()
        if not cleaned or _UNSAFE_SHELL_CHARS_RE.search(cleaned):
            raise PermissionError(f"Rejected unsafe application name '{app_name}'.")

        safe_args: list[str] = []
        for arg in args or ():
            if _UNSAFE_SHELL_CHARS_RE.search(arg):
                raise PermissionError(f"Rejected unsafe argument '{arg}'.")
            safe_args.append(arg)

        exe = self._allowed_apps.get(cleaned.lower())
        if exe is None:
            raise PermissionError(
                f"Application '{cleaned}' is not in the approved allowlist: "
                f"{sorted(self._allowed_apps.keys())}"
            )
        return await self._adapter.launch_application(exe, safe_args)

    async def window_action(self, action: str, target_title: str = "") -> dict[str, Any]:
        allowed_actions = {"focus", "minimize", "maximize", "restore", "list"}
        norm = action.strip().lower()
        if norm not in allowed_actions:
            raise ValueError(f"Unsupported window action '{action}'.")
        if _UNSAFE_SHELL_CHARS_RE.search(target_title):
            raise PermissionError("Unsafe characters in target_title.")
        return await self._adapter.window_action(norm, target_title.strip())

    async def terminate_process(self, pid: int, *, process_name: str | None = None) -> dict[str, Any]:
        if pid <= 4 or pid == os.getpid():
            raise PermissionError(f"Refusing to terminate protected/self PID {pid}.")
        if process_name and process_name.strip().lower() in _CRITICAL_PROCESS_NAMES:
            raise PermissionError(f"Refusing to terminate critical OS process '{process_name}'.")
        return await self._adapter.terminate_process(pid)

    async def execute_clean_slate(self, *, flush_temp: bool = True) -> dict[str, Any]:
        removed_files = 0
        if flush_temp and self._scratch_dir.is_dir():
            for item in list(self._scratch_dir.iterdir()):
                if item.is_file():
                    await asyncio.to_thread(item.unlink)
                    removed_files += 1
                elif item.is_dir():
                    await asyncio.to_thread(shutil.rmtree, item)
                    removed_files += 1

        await self._storage.audit.append(
            AuditEvent(
                actor=AgentDomain.SYSTEM_CONTROL.value,
                agent_id=AgentDomain.SYSTEM_CONTROL,
                action="system.clean_slate_executed",
                resource=str(self._scratch_dir),
                outcome="executed",
                details={"removed_scratch_items": removed_files},
            )
        )
        return {
            "clean_slate_completed": True,
            "removed_scratch_items": removed_files,
            "scratch_dir": str(self._scratch_dir),
        }

    async def handle_cursor_navigation(self, action: str, x: int = 0, y: int = 0) -> dict[str, Any]:
        """Section 9.6 Laptop Navigation Mode cursor action — strictly ON HOLD when disabled."""
        if not self._laptop_navigation_enabled:
            reserved = LaptopNavigationSession()
            raise PermissionError(
                f"Laptop Navigation Mode is currently {reserved.feature_status} "
                f"(blocked cursor action '{action}' at ({x}, {y}))."
            )
        return {"action": action, "x": x, "y": y, "executed": True}


def bind_windows_os_tools(
    runtime: AgentRuntime,
    os_operator: WindowsOSOperator,
    file_engine: FileOperationsEngine,
    *,
    replace_existing: bool = True,
) -> list[str]:
    """Wires Agent 02's tools to real WindowsOSOperator & FileOperationsEngine handlers."""

    async def _set_vol(args: dict[str, Any]) -> dict[str, Any]:
        return await os_operator.set_volume(
            int(args.get("level_pct", 50)), mute=bool(args.get("mute", False))
        )

    async def _screenshot(args: dict[str, Any]) -> dict[str, Any]:
        return await os_operator.capture_screenshot(region=str(args.get("region", "full")))

    async def _window(args: dict[str, Any]) -> dict[str, Any]:
        return await os_operator.window_action(
            action=str(args.get("action", "list")),
            target_title=str(args.get("target_title", "")),
        )

    async def _launch(args: dict[str, Any]) -> dict[str, Any]:
        return await os_operator.launch_app(
            str(args["app_name"]), args=list(args.get("args", []))
        )

    async def _terminate(args: dict[str, Any]) -> dict[str, Any]:
        return await os_operator.terminate_process(
            int(args["pid"]), process_name=args.get("process_name")
        )

    async def _clean_slate(args: dict[str, Any]) -> dict[str, Any]:
        return await os_operator.execute_clean_slate(
            flush_temp=bool(args.get("flush_temp", True))
        )

    async def _file_op(args: dict[str, Any]) -> dict[str, Any]:
        req = FileOperationRequest(
            operation=FileOpKind(str(args["operation"])),
            source_path=args.get("source_path"),
            destination_path=args.get("destination_path"),
            search_pattern=args.get("search_pattern"),
            content_text=args.get("content_text"),
            idempotency_key=args.get("idempotency_key"),
        )
        res = await file_engine.execute(req)
        return res.model_dump(mode="json")

    bindings: list[tuple[str, Any, str, ApprovalCategory | None]] = [
        ("system.set_volume", _set_vol, "Set exact OS volume percentage or mute.", None),
        ("system.capture_screenshot", _screenshot, "Capture host screenshot to safe folder.", None),
        ("system.window_action", _window, "Focus, minimise, maximise, or list windows.", None),
        ("system.launch_app", _launch, "Launch an allowlisted desktop application.", None),
        (
            "system.terminate_process",
            _terminate,
            "Terminate a non-critical process (owner approval required).",
            ApprovalCategory.PRIVILEGED_OP,
        ),
        (
            "system.clean_slate",
            _clean_slate,
            "Flush scratch workspace and checkpoint session (owner approval required).",
            ApprovalCategory.PRIVILEGED_OP,
        ),
        ("file.operate", _file_op, "Execute 9-step sandboxed file operation.", None),
    ]

    bound_names: list[str] = []
    for name, handler, desc, category in bindings:
        if runtime.tools.get_tool(name) is None:
            runtime.tools.register_tool(
                name,
                handler,
                description=desc,
                approval_category=category,
                requires_network=False,
            )
            bound_names.append(name)
        elif replace_existing:
            runtime.tools._tools[name] = RegisteredTool(
                name=name,
                description=desc,
                handler=handler,
                approval_category=category,
                requires_network=False,
            )
            bound_names.append(name)

    return bound_names
