from __future__ import annotations

from typing import Any

from jarvis_contracts import ConnectorStatus, DataFreshness

from backend.security import SecurityRuntime

from .base import BaseHTTPTransport, BaseLiveConnector, LiveConnectorResult


class UniversalMarketsConnector(BaseLiveConnector):
    """Fetches keyless Binance public spot quotes + optional Twelve Data NSE/US quotes."""

    connector_id = "connector_universal_markets"
    widget_id = "markets_universal"
    label = "Global & Indian Markets"
    ttl_seconds = 60.0

    def __init__(
        self,
        *,
        transport: BaseHTTPTransport,
        security: SecurityRuntime,
        twelve_data_api_key: str = "",
        crypto_symbols: tuple[str, ...] = ("BTCUSDT", "ETHUSDT"),
        equity_symbols: tuple[str, ...] = ("NIFTY", "SPX"),
    ) -> None:
        super().__init__(transport=transport, security=security)
        self._twelve_key = twelve_data_api_key.strip()
        self._crypto_symbols = crypto_symbols
        self._equity_symbols = equity_symbols

    async def _fetch_live(self) -> LiveConnectorResult:
        quotes: list[dict[str, Any]] = []
        unavailable_sources: list[str] = []

        # 1. Keyless Binance 24h Public Ticker
        for symbol in self._crypto_symbols:
            url = f"https://api.binance.com/api/v3/ticker/24hr?symbol={symbol}"
            try:
                resp = await self._transport.get(url)
                data = resp.json()
                price = float(data["lastPrice"])
                pct = round(float(data["priceChangePercent"]), 2)
                quotes.append(
                    {
                        "symbol": symbol,
                        "source": "binance_public",
                        "price": round(price, 2),
                        "change_pct": pct,
                        "currency": "USD",
                    }
                )
            except Exception:
                unavailable_sources.append(f"binance:{symbol}")

        # 2. Optional Twelve Data (NSE NIFTY / US SPX) when API key is configured
        if self._twelve_key:
            for sym in self._equity_symbols:
                url = (
                    f"https://api.twelvedata.com/quote?symbol={sym}"
                    f"&apikey={self._twelve_key}"
                )
                try:
                    resp = await self._transport.get(url)
                    data = resp.json()
                    if "close" in data:
                        quotes.append(
                            {
                                "symbol": sym,
                                "source": "twelve_data",
                                "price": round(float(data["close"]), 2),
                                "change_pct": round(float(data.get("percent_change", 0.0)), 2),
                                "currency": str(data.get("currency", "USD")),
                            }
                        )
                except Exception:
                    unavailable_sources.append(f"twelve_data:{sym}")
        else:
            unavailable_sources.append("twelve_data:api_key_unset")

        if not quotes:
            return LiveConnectorResult(
                connector_id=self.connector_id,
                widget_id=self.widget_id,
                label=self.label,
                freshness=DataFreshness.UNAVAILABLE,
                status=ConnectorStatus.DISABLED,
                summary="Unavailable (no live market endpoints reachable).",
                payload={"quotes": [], "unavailable_sources": unavailable_sources},
                error="no_live_quotes",
            )

        lead = quotes[0]
        delta_pct = lead["change_pct"]
        # Deterministic sparkline anchored on real open->last delta (no invented noise)
        prev_price = lead["price"] / max(0.01, 1.0 + (delta_pct / 100.0))
        sparkline = [
            round(prev_price + (lead["price"] - prev_price) * (i / 5.0), 2)
            for i in range(6)
        ]

        summary = " · ".join(
            f"{q['symbol']} {q['price']} ({'+' if q['change_pct'] >= 0 else ''}{q['change_pct']}%)"
            for q in quotes[:3]
        )
        return LiveConnectorResult(
            connector_id=self.connector_id,
            widget_id=self.widget_id,
            label=self.label,
            freshness=DataFreshness.LIVE,
            status=ConnectorStatus.READ_TESTED,
            summary=summary,
            payload={
                "quotes": quotes,
                "delta_pct": delta_pct,
                "sparkline": sparkline,
                "unavailable_sources": unavailable_sources,
            },
        )
