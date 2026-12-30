from __future__ import annotations

from typing import Any
import xml.etree.ElementTree as ET

from jarvis_contracts import ConnectorStatus, DataFreshness

from backend.security import SecurityRuntime

from .base import BaseHTTPTransport, BaseLiveConnector, LiveConnectorResult

DEFAULT_RSS_FEEDS: tuple[tuple[str, str], ...] = (
    ("BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("BBC Technology", "https://feeds.bbci.co.uk/news/technology/rss.xml"),
    ("The Hindu", "https://www.thehindu.com/news/national/feeder/default.rss"),
)


class VerifiedRSSNewsConnector(BaseLiveConnector):
    """Keyless RSS news aggregator with mandatory Layer 2 PromptInjectionGuard sanitization."""

    connector_id = "connector_rss_feeds"
    widget_id = "news_global"
    label = "Global & India News"
    ttl_seconds = 900.0

    def __init__(
        self,
        *,
        transport: BaseHTTPTransport,
        security: SecurityRuntime,
        feeds: tuple[tuple[str, str], ...] = DEFAULT_RSS_FEEDS,
        max_per_feed: int = 4,
    ) -> None:
        super().__init__(transport=transport, security=security)
        self._feeds = feeds
        self._max_per_feed = max_per_feed

    async def _fetch_live(self) -> LiveConnectorResult:
        articles: list[dict[str, Any]] = []
        flagged_count = 0

        for source_name, url in self._feeds:
            try:
                resp = await self._transport.get(url)
                root = ET.fromstring(resp.body_text)
            except Exception:
                continue

            count = 0
            for item in root.findall(".//item"):
                raw_title = (item.findtext("title") or "").strip()
                raw_link = (item.findtext("link") or "").strip()
                raw_pub = (item.findtext("pubDate") or "").strip()
                if not raw_title:
                    continue
                sanitized_title, is_suspicious = self._sanitize_text(raw_title, source=url)
                if is_suspicious:
                    flagged_count += 1
                articles.append(
                    {
                        "source": source_name,
                        "title": sanitized_title,
                        "url": raw_link,
                        "published_at": raw_pub,
                        "injection_flagged": is_suspicious,
                    }
                )
                count += 1
                if count >= self._max_per_feed:
                    break

        if not articles:
            return LiveConnectorResult(
                connector_id=self.connector_id,
                widget_id=self.widget_id,
                label=self.label,
                freshness=DataFreshness.UNAVAILABLE,
                status=ConnectorStatus.DISABLED,
                summary="Unavailable (RSS feeds unreachable).",
                payload={"articles": [], "flagged_injections": 0},
                error="no_rss_items",
            )

        lead_title = articles[0]["title"]
        return LiveConnectorResult(
            connector_id=self.connector_id,
            widget_id=self.widget_id,
            label=self.label,
            freshness=DataFreshness.LIVE,
            status=ConnectorStatus.READ_TESTED,
            summary=f"{len(articles)} headlines synced · Lead: {lead_title[:70]}",
            payload={
                "article_count": len(articles),
                "flagged_injections": flagged_count,
                "articles": articles,
            },
        )
