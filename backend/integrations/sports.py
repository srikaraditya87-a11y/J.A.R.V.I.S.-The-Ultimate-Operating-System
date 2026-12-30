from __future__ import annotations

from typing import Any

from jarvis_contracts import ConnectorStatus, DataFreshness

from backend.security import SecurityRuntime

from .base import BaseHTTPTransport, BaseLiveConnector, LiveConnectorResult


class UniversalSportsConnector(BaseLiveConnector):
    """Fetches keyless Jolpica F1 schedule + optional football-data.org v4 & CricAPI live scores."""

    connector_id = "connector_universal_sports"
    widget_id = "sports_universal"
    label = "Universal Live Sports"
    ttl_seconds = 300.0

    def __init__(
        self,
        *,
        transport: BaseHTTPTransport,
        security: SecurityRuntime,
        football_api_key: str = "",
        cricapi_key: str = "",
    ) -> None:
        super().__init__(transport=transport, security=security)
        self._football_key = football_api_key.strip()
        self._cricapi_key = cricapi_key.strip()

    async def _fetch_live(self) -> LiveConnectorResult:
        events: list[dict[str, Any]] = []
        unconfigured: list[str] = []

        # 1. Keyless Jolpica F1 Next Race
        try:
            resp = await self._transport.get("https://api.jolpi.ca/ergast/f1/current/next.json")
            races = (
                resp.json()
                .get("MRData", {})
                .get("RaceTable", {})
                .get("Races", [])
            )
            for race in races[:2]:
                events.append(
                    {
                        "sport": "f1",
                        "title": race.get("raceName", "Formula 1 Grand Prix"),
                        "date": race.get("date"),
                        "circuit": (race.get("Circuit") or {}).get("circuitName"),
                        "source": "jolpica_f1",
                    }
                )
        except Exception:
            unconfigured.append("jolpica_f1:unreachable")

        # 2. Optional football-data.org v4
        if self._football_key:
            try:
                resp = await self._transport.get(
                    "https://api.football-data.org/v4/matches",
                    headers={"X-Auth-Token": self._football_key},
                )
                matches = resp.json().get("matches") or []
                for m in matches[:5]:
                    score_ft = (m.get("score") or {}).get("fullTime") or {}
                    events.append(
                        {
                            "sport": "football",
                            "competition": (m.get("competition") or {}).get("name", "Football"),
                            "home": (m.get("homeTeam") or {}).get("name", "Home"),
                            "away": (m.get("awayTeam") or {}).get("name", "Away"),
                            "status": m.get("status", "SCHEDULED"),
                            "score": f"{score_ft.get('home', '-')}-{score_ft.get('away', '-')}",
                            "source": "football_data_v4",
                        }
                    )
            except Exception:
                unconfigured.append("football_data:error")
        else:
            unconfigured.append("football_data:api_key_unset")

        # 3. Optional CricAPI live matches
        if self._cricapi_key:
            try:
                resp = await self._transport.get(
                    f"https://api.cricapi.com/v1/currentMatches?apikey={self._cricapi_key}&offset=0"
                )
                matches = resp.json().get("data") or []
                for m in matches[:5]:
                    events.append(
                        {
                            "sport": "cricket",
                            "title": m.get("name", "Cricket Match"),
                            "status": m.get("status", ""),
                            "source": "cricapi",
                        }
                    )
            except Exception:
                unconfigured.append("cricapi:error")
        else:
            unconfigured.append("cricapi:api_key_unset")

        if not events:
            return LiveConnectorResult(
                connector_id=self.connector_id,
                widget_id=self.widget_id,
                label=self.label,
                freshness=DataFreshness.UNAVAILABLE,
                status=ConnectorStatus.DISABLED,
                summary="Unavailable (sports feeds offline or API keys unset).",
                payload={"events": [], "unconfigured": unconfigured},
                error="no_sports_events",
            )

        sports_seen = sorted({str(e["sport"]) for e in events})
        return LiveConnectorResult(
            connector_id=self.connector_id,
            widget_id=self.widget_id,
            label=self.label,
            freshness=DataFreshness.LIVE,
            status=ConnectorStatus.READ_TESTED,
            summary=f"{len(events)} live/upcoming event(s) across {', '.join(sports_seen)}.",
            payload={
                "sports_covered": sports_seen,
                "events": events,
                "unconfigured": unconfigured,
            },
        )
