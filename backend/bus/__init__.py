"""Layer 2: Event Bus (Redis Streams + durable local WAL Streams fallback).

Dependency rule: May ONLY import stdlib, third-party drivers,
jarvis_contracts (Layer 0), backend.kernel (Layer 0), and backend.bus.*
"""

from __future__ import annotations

from jarvis_contracts import KernelLayer

from backend.kernel import JarvisKernel, ServiceDescriptor

from .events import BusEvent, StreamChannel
from .stream_bus import EventBus


def register_bus_services(kernel: JarvisKernel, bus: EventBus) -> EventBus:
    kernel.register_service(
        ServiceDescriptor(
            name="event_bus",
            layer=KernelLayer.SECURITY_BUS,
            required=True,
            description="Durable streams event bus (Redis Streams + local WAL fallback).",
            startup=bus.start,
            shutdown=bus.stop,
            health_check=bus.health_check,
        )
    )
    return bus


__all__ = [
    "BusEvent",
    "EventBus",
    "StreamChannel",
    "register_bus_services",
]
