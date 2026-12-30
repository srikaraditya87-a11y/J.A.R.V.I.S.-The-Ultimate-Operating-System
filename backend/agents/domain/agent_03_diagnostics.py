from __future__ import annotations

import ctypes
import os
from pathlib import Path
import platform
import shutil
import socket
from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    ModelRoutingProfile,
    SubagentDescriptor,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult

try:
    import psutil  # type: ignore[import-not-found]
except ImportError:
    psutil = None


def _read_live_cpu() -> dict[str, Any]:
    logical_cores = os.cpu_count() or 0
    data: dict[str, Any] = {
        "logical_cores": logical_cores,
        "architecture": platform.machine(),
        "processor": platform.processor() or "unknown",
        "source": "psutil" if psutil is not None else "stdlib",
    }
    if psutil is not None:
        data["usage_pct"] = float(psutil.cpu_percent(interval=0.0))
        data["physical_cores"] = psutil.cpu_count(logical=False)
    elif hasattr(os, "getloadavg"):
        try:
            load1, load5, load15 = os.getloadavg()
            data["load_avg_1m"] = round(load1, 3)
            data["load_avg_5m"] = round(load5, 3)
            data["load_avg_15m"] = round(load15, 3)
            if logical_cores > 0:
                data["estimated_load_pct"] = round(min(100.0, (load1 / logical_cores) * 100.0), 1)
        except OSError:
            data["load_avg_status"] = "unavailable"
    return data


def _read_live_memory() -> dict[str, Any]:
    if psutil is not None:
        vm = psutil.virtual_memory()
        return {
            "total_bytes": int(vm.total),
            "available_bytes": int(vm.available),
            "used_pct": round(float(vm.percent), 1),
            "status": "live",
            "source": "psutil",
        }

    # Linux / WSL2 /proc/meminfo
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        kv: dict[str, int] = {}
        for line in meminfo.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                kv[parts[0].rstrip(":")] = int(parts[1]) * 1024
        total = kv.get("MemTotal", 0)
        avail = kv.get("MemAvailable", kv.get("MemFree", 0))
        if total > 0:
            used_pct = round(((total - avail) / total) * 100.0, 1)
            return {
                "total_bytes": total,
                "available_bytes": avail,
                "used_pct": used_pct,
                "status": "live",
                "source": "proc_meminfo",
            }

    # Native Windows GlobalMemoryStatusEx via stdlib ctypes
    if platform.system() == "Windows":
        try:
            class _MemoryStatusEx(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = _MemoryStatusEx()
            stat.dwLength = ctypes.sizeof(_MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
                return {
                    "total_bytes": int(stat.ullTotalPhys),
                    "available_bytes": int(stat.ullAvailPhys),
                    "used_pct": float(stat.dwMemoryLoad),
                    "status": "live",
                    "source": "win32_ctypes",
                }
        except Exception:
            pass

    return {"status": "unavailable", "reason": "No supported OS memory probe available."}


def _read_live_storage(target_path: str = ".") -> dict[str, Any]:
    usage = shutil.disk_usage(target_path)
    used_pct = round((usage.used / usage.total) * 100.0, 1) if usage.total > 0 else 0.0
    return {
        "path": str(Path(target_path).resolve()),
        "total_bytes": int(usage.total),
        "used_bytes": int(usage.used),
        "free_bytes": int(usage.free),
        "used_pct": used_pct,
        "status": "live",
        "source": "stdlib_shutil",
    }


def _read_live_gpu() -> dict[str, Any]:
    # Honest probe: never fabricate GPU temperature or VRAM if driver CLI is absent
    nvidia_smi = shutil.which("nvidia-smi")
    if nvidia_smi is None:
        return {
            "status": "unavailable",
            "reason": "No supported GPU telemetry CLI (e.g. nvidia-smi) detected on host.",
        }
    return {
        "status": "detected",
        "probe_binary": nvidia_smi,
        "note": "GPU CLI available; active polling deferred to telemetry sampler.",
    }


def _read_live_network() -> dict[str, Any]:
    hostname = socket.gethostname()
    data: dict[str, Any] = {
        "hostname": hostname,
        "status": "live",
        "source": "psutil" if psutil is not None else "stdlib_socket",
    }
    if psutil is not None:
        counters = psutil.net_io_counters()
        data["bytes_sent"] = int(counters.bytes_sent)
        data["bytes_recv"] = int(counters.bytes_recv)
    else:
        try:
            data["local_ip"] = socket.gethostbyname(hostname)
        except OSError:
            data["local_ip"] = "127.0.0.1"
    return data


class CPUMonitorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="diag_cpu_monitor",
            name="CPU Monitor",
            parent_domain=AgentDomain.DIAGNOSTICS,
            role="Reads live host CPU core count, architecture, and load metrics.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        metrics = _read_live_cpu()
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"CPU live: {metrics['logical_cores']} logical cores ({metrics['source']}).",
            data=metrics,
        )


class GPUMonitorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="diag_gpu_monitor",
            name="GPU Monitor",
            parent_domain=AgentDomain.DIAGNOSTICS,
            role="Checks host GPU telemetry availability without fabricating readings.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        metrics = _read_live_gpu()
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"GPU telemetry status: {metrics['status']}.",
            data=metrics,
        )


class MemoryMonitorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="diag_memory_monitor",
            name="Memory Monitor",
            parent_domain=AgentDomain.DIAGNOSTICS,
            role="Reads live host RAM utilisation across Windows and Linux/WSL2.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        metrics = _read_live_memory()
        used_str = f"{metrics['used_pct']}%" if "used_pct" in metrics else metrics["status"]
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"RAM telemetry: {used_str}.",
            data=metrics,
        )


class StorageMonitorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="diag_storage_monitor",
            name="Storage Monitor",
            parent_domain=AgentDomain.DIAGNOSTICS,
            role="Reads live filesystem disk capacity and free space thresholds.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        metrics = _read_live_storage(str(payload.get("storage_path", ".")))
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Storage usage at {metrics['used_pct']}%.",
            data=metrics,
        )


class NetworkMonitorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="diag_network_monitor",
            name="Network Monitor",
            parent_domain=AgentDomain.DIAGNOSTICS,
            role="Reads host network identity and interface counters.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        metrics = _read_live_network()
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Network host '{metrics['hostname']}' verified.",
            data=metrics,
        )


class DiagnosticsAgent(BaseAgent):
    """AGENT 03 — Diagnostics (5 subagents) reading real live OS telemetry."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            CPUMonitorSubagent(),
            GPUMonitorSubagent(),
            MemoryMonitorSubagent(),
            StorageMonitorSubagent(),
            NetworkMonitorSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.DIAGNOSTICS,
            display_name="Diagnostics Agent",
            role="Monitors real host CPU, GPU, RAM, storage, and network health.",
            default_routing=ModelRoutingProfile.FAST,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(),
            memory_scopes=("session", "execution"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        await ctx.report_progress(20.0, ["diag_cpu_monitor", "diag_memory_monitor"])
        cpu = await self.run_subagent(ctx, "diag_cpu_monitor", ctx.task.payload)
        mem = await self.run_subagent(ctx, "diag_memory_monitor", ctx.task.payload)

        await ctx.report_progress(60.0, ["diag_storage_monitor", "diag_gpu_monitor", "diag_network_monitor"])
        storage = await self.run_subagent(ctx, "diag_storage_monitor", ctx.task.payload)
        gpu = await self.run_subagent(ctx, "diag_gpu_monitor", ctx.task.payload)
        net = await self.run_subagent(ctx, "diag_network_monitor", ctx.task.payload)

        alerts: list[str] = []
        if mem.data.get("used_pct", 0.0) >= 90.0:
            alerts.append(f"High memory usage: {mem.data['used_pct']}%")
        if storage.data.get("used_pct", 0.0) >= 90.0:
            alerts.append(f"Low available storage: {storage.data['used_pct']}% used")

        payload = {
            "cpu": cpu.data,
            "gpu": gpu.data,
            "memory": mem.data,
            "storage": storage.data,
            "network": net.data,
            "alerts": alerts,
        }
        return AgentTaskResult(
            succeeded=True,
            summary=(
                f"Live sweep complete: {cpu.data['logical_cores']} cores, "
                f"storage {storage.data['used_pct']}% used, {len(alerts)} alert(s)."
            ),
            data=payload,
            subagent_outputs={
                cpu.subagent_id: cpu.data,
                gpu.subagent_id: gpu.data,
                mem.subagent_id: mem.data,
                storage.subagent_id: storage.data,
                net.subagent_id: net.data,
            },
        )
