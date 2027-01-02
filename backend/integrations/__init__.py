"""Layer 5: Universal Live Connectors — Weather/AQI, Markets, Verified RSS News & Live Sports.

Dependency rule: May ONLY import stdlib, third-party libs, jarvis_contracts (Layer 0),
backend.kernel (Layer 0), backend.storage (Layer 1), backend.bus (Layer 2),
backend.security (Layer 2), backend.orchestrator (Layer 3), backend.agents (Layer 4),
backend.commands (Layer 4), backend.voice (Layer 5), backend.computer (Layer 5),
and backend.integrations.*
"""

from .base import (
    BaseHTTPTransport,
    BaseLiveConnector,
    ConnectorSecurityError,
    HTTPResponsePayload,
    LiveConnectorResult,
    StubHTTPTransport,
    UrllibHTTPTransport,
    validate_public_https_url,
)
from .hub import (
    LiveConnectorsConfig,
    LiveFeedCoordinator,
    compute_next_interval_seconds,
    register_live_feed_service,
)
from .markets import UniversalMarketsConnector
from .news import DEFAULT_RSS_FEEDS, VerifiedRSSNewsConnector
from .sports import UniversalSportsConnector
from .weather import OpenMeteoWeatherConnector

__all__ = [
    "BaseHTTPTransport",
    "BaseLiveConnector",
    "ConnectorSecurityError",
    "DEFAULT_RSS_FEEDS",
    "HTTPResponsePayload",
    "LiveConnectorResult",
    "LiveConnectorsConfig",
    "LiveFeedCoordinator",
    "OpenMeteoWeatherConnector",
    "StubHTTPTransport",
    "UniversalMarketsConnector",
    "UniversalSportsConnector",
    "UrllibHTTPTransport",
    "VerifiedRSSNewsConnector",
    "compute_next_interval_seconds",
    "register_live_feed_service",
    "validate_public_https_url",
]
