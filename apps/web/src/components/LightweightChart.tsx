"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ColorType,
  CrosshairMode,
  createChart,
  type AreaData,
  type CandlestickData,
  type HistogramData,
  type IChartApi,
  type LineData,
  type UTCTimestamp,
} from "lightweight-charts";
import { useWorkspace } from "@/context/WorkspaceContext";
import { formatINR, toNum } from "@/lib/format";
import type { CandleBar, EquityPoint, IndicatorPoint } from "@/types/api";

function parseEpochSeconds(iso: string): UTCTimestamp | null {
  const ms = Date.parse(iso);
  if (!Number.isFinite(ms)) return null;
  return Math.floor(ms / 1000) as UTCTimestamp;
}

interface ChartLegend {
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  ema20?: number;
  ema50?: number;
}

export function PriceChart({
  bars,
  indicators,
  showEma20 = true,
  showEma50 = true,
  showVolume = true,
  height = 410,
}: {
  bars: CandleBar[];
  indicators: IndicatorPoint[];
  showEma20?: boolean;
  showEma50?: boolean;
  showVolume?: boolean;
  height?: number;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const { theme } = useWorkspace();
  const [legend, setLegend] = useState<ChartLegend | null>(null);

  const normalized = useMemo(() => {
    const indByTs = new Map<number, IndicatorPoint>();
    for (const pt of indicators) {
      const t = parseEpochSeconds(pt.ts);
      if (t !== null) indByTs.set(t, pt);
    }

    const dedup = new Map<
      number,
      {
        candle: CandlestickData<UTCTimestamp>;
        vol: HistogramData<UTCTimestamp>;
        ema20?: LineData<UTCTimestamp>;
        ema50?: LineData<UTCTimestamp>;
      }
    >();

    for (const bar of bars) {
      const time = parseEpochSeconds(bar.ts);
      if (time === null) continue;
      const open = toNum(bar.open);
      const high = toNum(bar.high);
      const low = toNum(bar.low);
      const close = toNum(bar.close);
      const volume = toNum(bar.volume);
      const bullish = close >= open;
      const ind = indByTs.get(time);

      dedup.set(time, {
        candle: { time, open, high, low, close },
        vol: {
          time,
          value: volume,
          color: bullish
            ? "rgba(16, 185, 129, 0.35)"
            : "rgba(239, 68, 68, 0.35)",
        },
        ema20:
          ind && ind.ema20 !== null && ind.ema20 !== undefined
            ? { time, value: toNum(ind.ema20) }
            : undefined,
        ema50:
          ind && ind.ema50 !== null && ind.ema50 !== undefined
            ? { time, value: toNum(ind.ema50) }
            : undefined,
      });
    }

    const sortedKeys = Array.from(dedup.keys()).sort((a, b) => a - b);
    const candles: CandlestickData<UTCTimestamp>[] = [];
    const volumes: HistogramData<UTCTimestamp>[] = [];
    const ema20Series: LineData<UTCTimestamp>[] = [];
    const ema50Series: LineData<UTCTimestamp>[] = [];

    for (const key of sortedKeys) {
      const item = dedup.get(key)!;
      candles.push(item.candle);
      volumes.push(item.vol);
      if (item.ema20) ema20Series.push(item.ema20);
      if (item.ema50) ema50Series.push(item.ema50);
    }

    return { candles, volumes, ema20Series, ema50Series };
  }, [bars, indicators]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const isDark = theme === "dark";
    const bgColor = isDark ? "#0f1520" : "#ffffff";
    const textColor = isDark ? "#94a3b8" : "#475569";
    const gridColor = isDark ? "rgba(30, 41, 59, 0.6)" : "rgba(203, 213, 225, 0.65)";
    const borderColor = isDark ? "#1e293b" : "#dce3ec";

    const chart = createChart(container, {
      width: container.clientWidth || 640,
      height,
      layout: {
        background: { type: ColorType.Solid, color: bgColor },
        textColor,
        fontFamily: "var(--font-jetbrains-mono), ui-monospace, monospace",
        fontSize: 11,
        attributionLogo: true,
      },
      grid: {
        vertLines: { color: gridColor },
        horzLines: { color: gridColor },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
      },
      rightPriceScale: {
        borderColor,
      },
      timeScale: {
        borderColor,
        timeVisible: true,
        secondsVisible: false,
      },
    });
    chartRef.current = chart;

    const candleSeries = chart.addCandlestickSeries({
      upColor: "#10b981",
      downColor: "#ef4444",
      borderUpColor: "#10b981",
      borderDownColor: "#ef4444",
      wickUpColor: "#10b981",
      wickDownColor: "#ef4444",
    });
    candleSeries.setData(normalized.candles);

    const volumeSeries = showVolume
      ? chart.addHistogramSeries({
          priceFormat: { type: "volume" },
          priceScaleId: "",
        })
      : null;

    if (volumeSeries) {
      volumeSeries.priceScale().applyOptions({
        scaleMargins: {
          top: 0.8,
          bottom: 0,
        },
      });
      volumeSeries.setData(normalized.volumes);
    }

    const ema20Line =
      showEma20 && normalized.ema20Series.length > 0
        ? chart.addLineSeries({
            color: "#38bdf8",
            lineWidth: 2,
            priceLineVisible: false,
            lastValueVisible: true,
            title: "EMA20",
          })
        : null;
    if (ema20Line) ema20Line.setData(normalized.ema20Series);

    const ema50Line =
      showEma50 && normalized.ema50Series.length > 0
        ? chart.addLineSeries({
            color: "#f59e0b",
            lineWidth: 2,
            priceLineVisible: false,
            lastValueVisible: true,
            title: "EMA50",
          })
        : null;
    if (ema50Line) ema50Line.setData(normalized.ema50Series);

    chart.timeScale().fitContent();

    const lastCandle = normalized.candles[normalized.candles.length - 1];
    const lastVol = normalized.volumes[normalized.volumes.length - 1];
    const lastEma20 = normalized.ema20Series[normalized.ema20Series.length - 1];
    const lastEma50 = normalized.ema50Series[normalized.ema50Series.length - 1];
    if (lastCandle) {
      setLegend({
        open: lastCandle.open,
        high: lastCandle.high,
        low: lastCandle.low,
        close: lastCandle.close,
        volume: lastVol?.value ?? 0,
        ema20: lastEma20?.value,
        ema50: lastEma50?.value,
      });
    }

    chart.subscribeCrosshairMove((param) => {
      if (!param.time) return;
      const c = param.seriesData.get(candleSeries) as
        | CandlestickData<UTCTimestamp>
        | undefined;
      if (!c) return;
      const v = volumeSeries
        ? (param.seriesData.get(volumeSeries) as HistogramData<UTCTimestamp> | undefined)
        : undefined;
      const e20 = ema20Line
        ? (param.seriesData.get(ema20Line) as LineData<UTCTimestamp> | undefined)
        : undefined;
      const e50 = ema50Line
        ? (param.seriesData.get(ema50Line) as LineData<UTCTimestamp> | undefined)
        : undefined;
      setLegend({
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
        volume: v?.value ?? 0,
        ema20: e20?.value,
        ema50: e50?.value,
      });
    });

    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) {
        if (entry.contentRect.width > 0) {
          chart.applyOptions({ width: Math.floor(entry.contentRect.width) });
        }
      }
    });
    observer.observe(container);

    return () => {
      observer.disconnect();
      chart.remove();
      chartRef.current = null;
    };
  }, [normalized, showEma20, showEma50, showVolume, theme, height]);

  return (
    <div className="relative w-full overflow-hidden rounded-lg border border-subtle bg-surface">
      {legend && (
        <div className="pointer-events-none absolute left-3 top-2 z-10 flex flex-wrap items-center gap-x-3 gap-y-1 rounded bg-canvas/80 px-2.5 py-1 text-[11px] backdrop-blur-sm num-mono">
          <span className="text-ink-muted">
            O <span className="text-ink-primary">{formatINR(legend.open)}</span>
          </span>
          <span className="text-ink-muted">
            H <span className="text-ink-primary">{formatINR(legend.high)}</span>
          </span>
          <span className="text-ink-muted">
            L <span className="text-ink-primary">{formatINR(legend.low)}</span>
          </span>
          <span className="text-ink-muted">
            C{" "}
            <span
              className={
                legend.close >= legend.open ? "text-emerald-400" : "text-rose-400"
              }
            >
              {formatINR(legend.close)}
            </span>
          </span>
          <span className="text-ink-muted">
            Vol <span className="text-ink-primary">{legend.volume.toLocaleString("en-IN")}</span>
          </span>
          {showEma20 && legend.ema20 !== undefined && (
            <span className="text-sky-400">EMA20 {legend.ema20.toFixed(2)}</span>
          )}
          {showEma50 && legend.ema50 !== undefined && (
            <span className="text-amber-400">EMA50 {legend.ema50.toFixed(2)}</span>
          )}
        </div>
      )}
      <div ref={containerRef} style={{ height }} className="w-full" />
    </div>
  );
}

export function EquityCurveChart({
  points,
  comparePoints,
  primaryLabel = "Strategy A",
  compareLabel = "Strategy B",
  height = 260,
}: {
  points: EquityPoint[];
  comparePoints?: EquityPoint[];
  primaryLabel?: string;
  compareLabel?: string;
  height?: number;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const { theme } = useWorkspace();

  const seriesData = useMemo(() => {
    const mapA = new Map<number, number>();
    for (const pt of points) {
      const t = parseEpochSeconds(pt.ts);
      if (t !== null) mapA.set(t, toNum(pt.equity));
    }
    const primary: AreaData<UTCTimestamp>[] = Array.from(mapA.entries())
      .sort((a, b) => a[0] - b[0])
      .map(([t, v]) => ({ time: t as UTCTimestamp, value: v }));

    let secondary: LineData<UTCTimestamp>[] = [];
    if (comparePoints && comparePoints.length > 0) {
      const mapB = new Map<number, number>();
      for (const pt of comparePoints) {
        const t = parseEpochSeconds(pt.ts);
        if (t !== null) mapB.set(t, toNum(pt.equity));
      }
      secondary = Array.from(mapB.entries())
        .sort((a, b) => a[0] - b[0])
        .map(([t, v]) => ({ time: t as UTCTimestamp, value: v }));
    }

    return { primary, secondary };
  }, [points, comparePoints]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const isDark = theme === "dark";
    const chart = createChart(container, {
      width: container.clientWidth || 600,
      height,
      layout: {
        background: {
          type: ColorType.Solid,
          color: isDark ? "#0f1520" : "#ffffff",
        },
        textColor: isDark ? "#94a3b8" : "#475569",
        fontFamily: "var(--font-jetbrains-mono), ui-monospace, monospace",
        fontSize: 11,
        attributionLogo: true,
      },
      grid: {
        vertLines: {
          color: isDark ? "rgba(30, 41, 59, 0.55)" : "rgba(203, 213, 225, 0.6)",
        },
        horzLines: {
          color: isDark ? "rgba(30, 41, 59, 0.55)" : "rgba(203, 213, 225, 0.6)",
        },
      },
      rightPriceScale: {
        borderColor: isDark ? "#1e293b" : "#dce3ec",
      },
      timeScale: {
        borderColor: isDark ? "#1e293b" : "#dce3ec",
        timeVisible: true,
      },
    });

    const area = chart.addAreaSeries({
      lineColor: "#10b981",
      topColor: "rgba(16, 185, 129, 0.28)",
      bottomColor: "rgba(16, 185, 129, 0.02)",
      lineWidth: 2,
      title: primaryLabel,
    });
    area.setData(seriesData.primary);

    if (seriesData.secondary.length > 0) {
      const lineB = chart.addLineSeries({
        color: "#38bdf8",
        lineWidth: 2,
        title: compareLabel,
      });
      lineB.setData(seriesData.secondary);
    }

    chart.timeScale().fitContent();

    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) {
        if (entry.contentRect.width > 0) {
          chart.applyOptions({ width: Math.floor(entry.contentRect.width) });
        }
      }
    });
    observer.observe(container);

    return () => {
      observer.disconnect();
      chart.remove();
    };
  }, [seriesData, theme, height, primaryLabel, compareLabel]);

  if (seriesData.primary.length === 0) {
    return (
      <div
        style={{ height }}
        className="flex items-center justify-center rounded-lg border border-dashed border-subtle text-xs text-ink-muted"
      >
        Equity curve points will appear after completed executions or backtest runs.
      </div>
    );
  }

  return (
    <div className="w-full overflow-hidden rounded-lg border border-subtle bg-surface">
      <div ref={containerRef} style={{ height }} className="w-full" />
    </div>
  );
}
