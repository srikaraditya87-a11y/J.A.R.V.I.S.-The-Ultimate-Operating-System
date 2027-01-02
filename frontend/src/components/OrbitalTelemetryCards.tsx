"use client";

import React from "react";
import type { DeckTelemetryFrame, FeedWidgetStatus } from "../lib/deckTypes";

interface OrbitalTelemetryCardsProps {
  telemetry: DeckTelemetryFrame | null;
  wsLatencyMs: number | null;
  loadHistory: number[];
  accentHex: string;
  onRefreshFeeds?: () => void;
}

function MiniSparkline({
  values,
  color,
  width = 112,
  height = 28,
}: {
  values: number[];
  color: string;
  width?: number;
  height?: number;
}) {
  if (values.length < 2) {
    return (
      <svg width={width} height={height} className="opacity-40" aria-hidden="true">
        <line
          x1={0}
          y1={height / 2}
          x2={width}
          y2={height / 2}
          stroke={color}
          strokeDasharray="3 3"
          strokeWidth={1.2}
        />
      </svg>
    );
  }

  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = Math.max(1, max - min);
  const pts = values
    .map((v, idx) => {
      const x = (idx / (values.length - 1)) * width;
      const y = height - 3 - ((v - min) / span) * (height - 6);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  return (
    <svg width={width} height={height} aria-hidden="true">
      <polyline
        fill="none"
        stroke={color}
        strokeWidth={1.6}
        strokeLinecap="round"
        strokeLinejoin="round"
        points={pts}
      />
    </svg>
  );
}

function findWidget(
  telemetry: DeckTelemetryFrame | null,
  widgetId: string
): FeedWidgetStatus | undefined {
  return telemetry?.feed_widgets.find((w) => w.widget_id === widgetId);
}

export function OrbitalTelemetryCards({
  telemetry,
  wsLatencyMs,
  loadHistory,
  accentHex,
  onRefreshFeeds,
}: OrbitalTelemetryCardsProps) {
  const weather = findWidget(telemetry, "weather_hyderabad");
  const markets = findWidget(telemetry, "markets_universal");
  const vitals = telemetry?.host_vitals ?? {};

  const weatherLive = weather?.freshness === "live";
  const marketsLive = markets?.freshness === "live";
  const liveTemp = weatherLive ? weather.payload?.temperature_c : null;
  const liveMarketDelta = marketsLive ? markets.payload?.delta_pct : null;
  const liveMarketSeries =
    marketsLive && Array.isArray(markets.payload?.sparkline)
      ? (markets.payload.sparkline as number[])
      : [];

  const loadValue =
    vitals.cpu_load_pct ?? vitals.ram_used_pct ?? vitals.disk_used_pct ?? null;
  const loadLabel =
    vitals.cpu_load_pct != null
      ? "CPU Load"
      : vitals.ram_used_pct != null
        ? "RAM Load"
        : "Disk Usage";

  return (
    <div className="pointer-events-none fixed inset-0 z-10 hidden items-center justify-center lg:flex">
      <div className="relative h-[440px] w-[780px] max-w-[64vw]">
        {/* Top-Left: Weather & AQI (Hyderabad — strictly honest UNAVAILABLE when offline) */}
        <section className="pointer-events-auto absolute top-4 left-2 w-48 rounded-2xl border border-cyan-400/25 bg-[#050A14]/80 p-3.5 shadow-[0_0_24px_rgba(0,212,255,0.1)] backdrop-blur-xl">
          <div className="flex items-center justify-between text-[11px] text-slate-300">
            <span>Hyderabad</span>
            <span className="rounded border border-white/10 px-1.5 py-0.5 text-[9px] uppercase text-slate-400">
              {weather?.freshness ?? "unavailable"}
            </span>
          </div>
          {weatherLive && liveTemp != null ? (
            <p className="mt-1.5 text-2xl font-semibold text-white">{String(liveTemp)}°C</p>
          ) : (
            <p className="mt-1.5 text-xs text-slate-400">Feed Offline</p>
          )}
          <p className="mt-1 truncate text-[10px] text-slate-500">
            {weather?.summary ?? "Open-Meteo connector inactive"}
          </p>
        </section>

        {/* Top-Right: Global & Indian Markets + Sparkline */}
        <section className="pointer-events-auto absolute top-4 right-2 w-52 rounded-2xl border border-cyan-400/25 bg-[#050A14]/80 p-3.5 shadow-[0_0_24px_rgba(0,212,255,0.1)] backdrop-blur-xl">
          <div className="flex items-center justify-between text-[11px] text-slate-300">
            <span>Global Markets</span>
            <span className="rounded border border-white/10 px-1.5 py-0.5 text-[9px] uppercase text-slate-400">
              {markets?.freshness ?? "unavailable"}
            </span>
          </div>
          <div className="mt-1.5 flex items-end justify-between gap-2">
            {marketsLive && liveMarketDelta != null ? (
              <span className="text-base font-semibold text-emerald-300">
                {Number(liveMarketDelta) >= 0 ? "+" : ""}
                {String(liveMarketDelta)}%
              </span>
            ) : (
              <span className="text-xs text-slate-400">UNAVAILABLE</span>
            )}
            <MiniSparkline values={liveMarketSeries} color={accentHex} width={86} height={24} />
          </div>
          {onRefreshFeeds && (
            <button
              type="button"
              onClick={onRefreshFeeds}
              className="mt-2 w-full rounded border border-cyan-400/30 bg-black/60 py-1 text-[9px] uppercase tracking-widest text-cyan-300 transition hover:border-cyan-400/70 hover:bg-cyan-950/30"
            >
              Refresh Feeds
            </button>
          )}
        </section>

        {/* Bottom-Left: Real Live Host System Load + Rolling Sparkline */}
        <section className="pointer-events-auto absolute bottom-6 left-4 w-52 rounded-2xl border border-cyan-400/25 bg-[#050A14]/80 p-3.5 shadow-[0_0_24px_rgba(0,212,255,0.1)] backdrop-blur-xl">
          <div className="flex items-center justify-between text-[11px] text-slate-300">
            <span>System Load</span>
            <span className="text-[10px] text-slate-400">{loadLabel}</span>
          </div>
          <div className="mt-1.5 flex items-end justify-between gap-2">
            <span className="text-xl font-semibold text-white">
              {loadValue != null ? `${loadValue}%` : "--"}
            </span>
            <MiniSparkline values={loadHistory} color="#34D399" width={92} height={26} />
          </div>
          <p className="mt-1 text-[10px] text-slate-500">
            {vitals.logical_cores ?? "--"} cores · {vitals.disk_free_gb ?? "--"} GB free
          </p>
        </section>

        {/* Bottom-Right: Real Live Local WebSocket Network Latency */}
        <section className="pointer-events-auto absolute right-6 bottom-6 w-40 rounded-2xl border border-cyan-400/25 bg-[#050A14]/80 p-3.5 shadow-[0_0_24px_rgba(0,212,255,0.1)] backdrop-blur-xl">
          <p className="text-[11px] text-slate-300">Local Network</p>
          <div className="mt-1.5 flex items-center gap-2">
            <span
              className="h-2 w-2 rounded-full"
              style={{ backgroundColor: wsLatencyMs != null ? "#34D399" : "#64748B" }}
            />
            <span className="text-lg font-semibold text-white">
              {wsLatencyMs != null ? `${wsLatencyMs}ms` : "--"}
            </span>
          </div>
          <p className="mt-1 text-[10px] text-slate-500">127.0.0.1 WS RTT</p>
        </section>
      </div>
    </div>
  );
}
