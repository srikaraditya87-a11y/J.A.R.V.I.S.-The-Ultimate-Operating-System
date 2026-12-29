"""Kernel boot manager, 7-layer dependency validator, service registry, and health framework.

Dependency rule: backend.kernel may ONLY import stdlib, third-party framework
packages, jarvis_contracts (Layer 0), and backend.kernel submodules.
"""

from .boot import BootResult, JarvisKernel
from .config import KernelSettings
from .health import HealthMonitor, HealthStatus, RecoveryManager, ServiceHealthReport, SystemHealthSnapshot
from .manifest import BootManifest, ServiceDescriptor, ServiceRegistry, ServiceState
from .validator import DependencyViolation, LayerDependencyValidator, ValidationReport

__all__ = [
    "BootManifest",
    "BootResult",
    "DependencyViolation",
    "HealthMonitor",
    "HealthStatus",
    "JarvisKernel",
    "KernelSettings",
    "LayerDependencyValidator",
    "RecoveryManager",
    "ServiceDescriptor",
    "ServiceHealthReport",
    "ServiceRegistry",
    "ServiceState",
    "SystemHealthSnapshot",
    "ValidationReport",
]
