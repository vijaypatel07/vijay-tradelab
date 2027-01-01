"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ColorType,
  CrosshairMode,
  LineStyle,
  createChart,
  type AreaData,
  type CandlestickData,
  type HistogramData,
  type IChartApi,
  type ISeriesApi,
  type LineData,
  type SeriesMarker,
  type UTCTimestamp,
} from "lightweight-charts";
import { useWorkspace } from "@/context/WorkspaceContext";
import { formatINR, toNum } from "@/lib/format";
import type {
  CandleBar,
  EquityPoint,
  IndicatorPoint,
  TradeHistoryItem,
} from "@/types/api";

function parseEpochSeconds(iso: string): UTCTimestamp | null {
  const ms = Date.parse(iso);
  if (!Number.isFinite(ms)) return null;
  return Math.floor(ms / 1000) as UTCTimestamp;
}

export interface HorizontalPriceLine {
  id: string;
  price: number;
  label?: string;
  color?: string;
}

export interface PositionChartLevels {
  avgEntry?: number | null;
  stopLoss?: number | null;
  target?: number | null;
}

interface ChartLegend {
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  ema20?: number;
  ema50?: number;
  ema100?: number;
  ema200?: number;
  sma20?: number;
  sma50?: number;
  sma200?: number;
  rsi14?: number;
  macd?: number;
}

interface NormalizedChartData {
  sortedKeys: number[];
  candles: CandlestickData<UTCTimestamp>[];
  closeLines: LineData<UTCTimestamp>[];
  volumes: HistogramData<UTCTimestamp>[];
  ema20Series: LineData<UTCTimestamp>[];
  ema50Series: LineData<UTCTimestamp>[];
  ema100Series: LineData<UTCTimestamp>[];
  ema200Series: LineData<UTCTimestamp>[];
  sma20Series: LineData<UTCTimestamp>[];
  sma50Series: LineData<UTCTimestamp>[];
  sma200Series: LineData<UTCTimestamp>[];
  bbUpperSeries: LineData<UTCTimestamp>[];
  bbMiddleSeries: LineData<UTCTimestamp>[];
  bbLowerSeries: LineData<UTCTimestamp>[];
  supertrendSeries: LineData<UTCTimestamp>[];
  rsiSeries: LineData<UTCTimestamp>[];
  macdSeries: LineData<UTCTimestamp>[];
  macdSigSeries: LineData<UTCTimestamp>[];
  macdHistSeries: HistogramData<UTCTimestamp>[];
  markers: SeriesMarker<UTCTimestamp>[];
  tradeByBarTs: Map<number, TradeHistoryItem[]>;
}

function buildChartData(
  bars: CandleBar[],
  indicators: IndicatorPoint[],
  trades: TradeHistoryItem[]
): NormalizedChartData {
  const indByTs = new Map<number, IndicatorPoint>();
  for (const pt of indicators) {
    const t = parseEpochSeconds(pt.ts);
    if (t !== null) indByTs.set(t, pt);
  }

  const dedup = new Map<
    number,
    {
      candle: CandlestickData<UTCTimestamp>;
      line: LineData<UTCTimestamp>;
      vol: HistogramData<UTCTimestamp>;
      ema20?: LineData<UTCTimestamp>;
      ema50?: LineData<UTCTimestamp>;
      ema100?: LineData<UTCTimestamp>;
      ema200?: LineData<UTCTimestamp>;
      sma20?: LineData<UTCTimestamp>;
      sma50?: LineData<UTCTimestamp>;
      sma200?: LineData<UTCTimestamp>;
      bbUpper?: LineData<UTCTimestamp>;
      bbMiddle?: LineData<UTCTimestamp>;
      bbLower?: LineData<UTCTimestamp>;
      supertrend?: LineData<UTCTimestamp>;
      rsi14?: LineData<UTCTimestamp>;
      macd?: LineData<UTCTimestamp>;
      macdSig?: LineData<UTCTimestamp>;
      macdHist?: HistogramData<UTCTimestamp>;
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

    const makeLine = (val: unknown): LineData<UTCTimestamp> | undefined =>
      val !== null && val !== undefined ? { time, value: toNum(val as number | string) } : undefined;

    const histVal =
      ind && ind.macd_hist !== null && ind.macd_hist !== undefined
        ? toNum(ind.macd_hist)
        : null;

    dedup.set(time, {
      candle: { time, open, high, low, close },
      line: { time, value: close },
      vol: {
        time,
        value: volume,
        color: bullish
          ? "rgba(16, 185, 129, 0.32)"
          : "rgba(239, 68, 68, 0.32)",
      },
      ema20: makeLine(ind?.ema20),
      ema50: makeLine(ind?.ema50),
      ema100: makeLine(ind?.ema100),
      ema200: makeLine(ind?.ema200),
      sma20: makeLine(ind?.sma20),
      sma50: makeLine(ind?.sma50),
      sma200: makeLine(ind?.sma200),
      bbUpper: makeLine(ind?.bb_upper),
      bbMiddle: makeLine(ind?.bb_middle),
      bbLower: makeLine(ind?.bb_lower),
      supertrend: makeLine(ind?.supertrend),
      rsi14: makeLine(ind?.rsi14),
      macd: makeLine(ind?.macd),
      macdSig: makeLine(ind?.macd_signal),
      macdHist:
        histVal !== null
          ? {
              time,
              value: histVal,
              color:
                histVal >= 0
                  ? "rgba(16, 185, 129, 0.5)"
                  : "rgba(239, 68, 68, 0.5)",
            }
          : undefined,
    });
  }

  const sortedKeys = Array.from(dedup.keys()).sort((a, b) => a - b);
  const candles: CandlestickData<UTCTimestamp>[] = [];
  const closeLines: LineData<UTCTimestamp>[] = [];
  const volumes: HistogramData<UTCTimestamp>[] = [];
  const ema20Series: LineData<UTCTimestamp>[] = [];
  const ema50Series: LineData<UTCTimestamp>[] = [];
  const ema100Series: LineData<UTCTimestamp>[] = [];
  const ema200Series: LineData<UTCTimestamp>[] = [];
  const sma20Series: LineData<UTCTimestamp>[] = [];
  const sma50Series: LineData<UTCTimestamp>[] = [];
  const sma200Series: LineData<UTCTimestamp>[] = [];
  const bbUpperSeries: LineData<UTCTimestamp>[] = [];
  const bbMiddleSeries: LineData<UTCTimestamp>[] = [];
  const bbLowerSeries: LineData<UTCTimestamp>[] = [];
  const supertrendSeries: LineData<UTCTimestamp>[] = [];
  const rsiSeries: LineData<UTCTimestamp>[] = [];
  const macdSeries: LineData<UTCTimestamp>[] = [];
  const macdSigSeries: LineData<UTCTimestamp>[] = [];
  const macdHistSeries: HistogramData<UTCTimestamp>[] = [];

  for (const key of sortedKeys) {
    const item = dedup.get(key)!;
    candles.push(item.candle);
    closeLines.push(item.line);
    volumes.push(item.vol);
    if (item.ema20) ema20Series.push(item.ema20);
    if (item.ema50) ema50Series.push(item.ema50);
    if (item.ema100) ema100Series.push(item.ema100);
    if (item.ema200) ema200Series.push(item.ema200);
    if (item.sma20) sma20Series.push(item.sma20);
    if (item.sma50) sma50Series.push(item.sma50);
    if (item.sma200) sma200Series.push(item.sma200);
    if (item.bbUpper) bbUpperSeries.push(item.bbUpper);
    if (item.bbMiddle) bbMiddleSeries.push(item.bbMiddle);
    if (item.bbLower) bbLowerSeries.push(item.bbLower);
    if (item.supertrend) supertrendSeries.push(item.supertrend);
    if (item.rsi14) rsiSeries.push(item.rsi14);
    if (item.macd) macdSeries.push(item.macd);
    if (item.macdSig) macdSigSeries.push(item.macdSig);
    if (item.macdHist) macdHistSeries.push(item.macdHist);
  }

  // Align historical BUY/SELL execution markers onto closest bar timestamps
  const tradeByBarTs = new Map<number, TradeHistoryItem[]>();
  const markers: SeriesMarker<UTCTimestamp>[] = [];
  if (sortedKeys.length > 0 && trades.length > 0) {
    for (const tr of trades) {
      const execSec = parseEpochSeconds(tr.executed_at);
      if (execSec === null) continue;
      // Snap to matching bar or latest bar <= execution timestamp, or earliest bar
      let matched = sortedKeys[sortedKeys.length - 1];
      if (execSec <= sortedKeys[0]) {
        matched = sortedKeys[0];
      } else {
        for (let i = sortedKeys.length - 1; i >= 0; i--) {
          if (sortedKeys[i] <= execSec) {
            matched = sortedKeys[i];
            break;
          }
        }
      }
      const barTime = matched as UTCTimestamp;
      const bucket = tradeByBarTs.get(matched) ?? [];
      bucket.push(tr);
      tradeByBarTs.set(matched, bucket);
      const qtyNum = toNum(tr.quantity);
      const pxNum = toNum(tr.execution_price);
      markers.push({
        time: barTime,
        position: tr.side === "BUY" ? "belowBar" : "aboveBar",
        color: tr.side === "BUY" ? "#10b981" : "#ef4444",
        shape: tr.side === "BUY" ? "arrowUp" : "arrowDown",
        text: `${tr.side === "BUY" ? "B" : "S"} ${qtyNum}@₹${pxNum.toFixed(0)}`,
        size: 1,
      });
    }
    markers.sort((a, b) => Number(a.time) - Number(b.time));
  }

  return {
    sortedKeys,
    candles,
    closeLines,
    volumes,
    ema20Series,
    ema50Series,
    ema100Series,
    ema200Series,
    sma20Series,
    sma50Series,
    sma200Series,
    bbUpperSeries,
    bbMiddleSeries,
    bbLowerSeries,
    supertrendSeries,
    rsiSeries,
    macdSeries,
    macdSigSeries,
    macdHistSeries,
    markers,
    tradeByBarTs,
  };
}

/**
 * Cheap content signature so identical candle/indicator/trade payloads (for
 * example a 30-second quote refresh that returned the same daily bars) do not
 * rebuild the chart or reset the user's zoom/pan position.
 */
function computeChartSignature(
  bars: CandleBar[],
  indicators: IndicatorPoint[],
  trades: TradeHistoryItem[]
): string {
  const hash = (chunks: string[]): number => {
    let h = 5381;
    for (const chunk of chunks) {
      for (let k = 0; k < chunk.length; k++) {
        h = ((h << 5) + h + chunk.charCodeAt(k)) | 0;
      }
      h = ((h << 5) + h + 124) | 0; // separator
    }
    return h;
  };
  const barHash = hash(
    bars.map((b) => `${b.ts}|${b.open}|${b.high}|${b.low}|${b.close}|${b.volume}`)
  );
  const indHash = hash(
    indicators.map(
      (p) =>
        `${p.ts}|${p.ema20 ?? ""}|${p.ema50 ?? ""}|${p.ema100 ?? ""}|${p.ema200 ?? ""}|${p.sma20 ?? ""}|${p.sma50 ?? ""}|${p.sma200 ?? ""}|${p.bb_upper ?? ""}|${p.bb_middle ?? ""}|${p.bb_lower ?? ""}|${p.rsi14 ?? ""}|${p.macd ?? ""}|${p.macd_signal ?? ""}|${p.macd_hist ?? ""}`
    )
  );
  const tradeHash = hash(
    trades.map(
      (t) => `${t.trade_id}|${t.side}|${t.executed_at}|${t.quantity}|${t.execution_price}`
    )
  );
  return `${bars.length}:${barHash}:${indicators.length}:${indHash}:${trades.length}:${tradeHash}`;
}

export function PriceChart({
  bars,
  indicators,
  chartType = "candlestick",
  showEma20 = true,
  showEma50 = true,
  showEma100 = false,
  showEma200 = false,
  showSma20 = false,
  showSma50 = false,
  showSma200 = false,
  showBollinger = false,
  showSupertrend = false,
  showVolume = true,
  showRsi = false,
  showMacd = false,
  trades = [],
  positionLevels,
  horizontalLines = [],
  drawingLineMode = false,
  onAddHorizontalLine,
  onSelectTrade,
  height = 420,
}: {
  bars: CandleBar[];
  indicators: IndicatorPoint[];
  chartType?: "candlestick" | "line" | "area";
  showEma20?: boolean;
  showEma50?: boolean;
  showEma100?: boolean;
  showEma200?: boolean;
  showSma20?: boolean;
  showSma50?: boolean;
  showSma200?: boolean;
  showBollinger?: boolean;
  showSupertrend?: boolean;
  showVolume?: boolean;
  showRsi?: boolean;
  showMacd?: boolean;
  trades?: TradeHistoryItem[];
  positionLevels?: PositionChartLevels;
  horizontalLines?: HorizontalPriceLine[];
  drawingLineMode?: boolean;
  onAddHorizontalLine?: (price: number) => void;
  onSelectTrade?: (trade: TradeHistoryItem) => void;
  height?: number;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const rsiContainerRef = useRef<HTMLDivElement | null>(null);
  const macdContainerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const { theme } = useWorkspace();
  const [legend, setLegend] = useState<ChartLegend | null>(null);

  // Interaction callbacks live in refs so parent re-renders (e.g. typing a
  // quantity or a quote refresh) never recreate the chart or reset zoom/pan.
  const drawingLineModeRef = useRef(drawingLineMode);
  const onAddHorizontalLineRef = useRef(onAddHorizontalLine);
  const onSelectTradeRef = useRef(onSelectTrade);
  drawingLineModeRef.current = drawingLineMode;
  onAddHorizontalLineRef.current = onAddHorizontalLine;
  onSelectTradeRef.current = onSelectTrade;

  const dataSignature = useMemo(
    () => computeChartSignature(bars, indicators, trades),
    [bars, indicators, trades]
  );
  const normalizedCacheRef = useRef<{
    signature: string;
    value: NormalizedChartData;
  } | null>(null);
  if (
    normalizedCacheRef.current === null ||
    normalizedCacheRef.current.signature !== dataSignature
  ) {
    normalizedCacheRef.current = {
      signature: dataSignature,
      value: buildChartData(bars, indicators, trades),
    };
  }
  const normalized = normalizedCacheRef.current.value;

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const isDark = theme !== "light";
    const bgColor =
      theme === "amoled" ? "#000000" : isDark ? "#0B0E11" : "#ffffff";
    const textColor = isDark ? "#848E9C" : "#64748b";
    const gridColor = isDark ? "rgba(37, 43, 53, 0.55)" : "rgba(15, 23, 42, 0.06)";
    const borderColor = isDark ? "#252B35" : "#e2e8f0";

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

    let mainSeries:
      | ISeriesApi<"Candlestick">
      | ISeriesApi<"Line">
      | ISeriesApi<"Area">;

    const bullColor = isDark ? "#0ECB81" : "#059669";
    const bearColor = isDark ? "#F6465D" : "#e11d48";

    if (chartType === "line") {
      const s = chart.addLineSeries({
        color: bullColor,
        lineWidth: 2,
      });
      s.setData(normalized.closeLines);
      mainSeries = s;
    } else if (chartType === "area") {
      const s = chart.addAreaSeries({
        lineColor: bullColor,
        topColor: isDark ? "rgba(16, 185, 129, 0.24)" : "rgba(5, 150, 105, 0.16)",
        bottomColor: isDark ? "rgba(16, 185, 129, 0.02)" : "rgba(5, 150, 105, 0.01)",
        lineWidth: 2,
      });
      s.setData(normalized.closeLines);
      mainSeries = s;
    } else {
      const s = chart.addCandlestickSeries({
        upColor: bullColor,
        downColor: bearColor,
        borderUpColor: bullColor,
        borderDownColor: bearColor,
        wickUpColor: bullColor,
        wickDownColor: bearColor,
      });
      s.setData(normalized.candles);
      mainSeries = s;
    }

    if (normalized.markers.length > 0) {
      mainSeries.setMarkers(normalized.markers);
    }

    // Open position reference price lines (Avg Entry / SL / Target)
    if (positionLevels?.avgEntry && positionLevels.avgEntry > 0) {
      mainSeries.createPriceLine({
        price: positionLevels.avgEntry,
        color: "#38bdf8",
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        title: "Entry",
      });
    }
    if (positionLevels?.stopLoss && positionLevels.stopLoss > 0) {
      mainSeries.createPriceLine({
        price: positionLevels.stopLoss,
        color: "#ef4444",
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: true,
        title: "SL",
      });
    }
    if (positionLevels?.target && positionLevels.target > 0) {
      mainSeries.createPriceLine({
        price: positionLevels.target,
        color: "#10b981",
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: true,
        title: "Target",
      });
    }

    // Horizontal Support/Resistance user lines
    for (const hl of horizontalLines) {
      if (hl.price > 0) {
        mainSeries.createPriceLine({
          price: hl.price,
          color: hl.color ?? "#f59e0b",
          lineWidth: 1,
          lineStyle: LineStyle.Solid,
          axisLabelVisible: true,
          title: hl.label ?? "S/R",
        });
      }
    }

    const volumeSeries = showVolume
      ? chart.addHistogramSeries({
          priceFormat: { type: "volume" },
          priceScaleId: "",
        })
      : null;

    if (volumeSeries) {
      volumeSeries.priceScale().applyOptions({
        scaleMargins: {
          top: 0.82,
          bottom: 0,
        },
      });
      volumeSeries.setData(normalized.volumes);
    }

    const addOverlay = (
      enabled: boolean,
      data: LineData<UTCTimestamp>[],
      color: string,
      title: string,
      lineStyle = LineStyle.Solid
    ) => {
      if (!enabled || data.length === 0) return null;
      const s = chart.addLineSeries({
        color,
        lineWidth: 1,
        lineStyle,
        priceLineVisible: false,
        lastValueVisible: false,
        title,
      });
      s.setData(data);
      return s;
    };

    const ema20Line = addOverlay(showEma20, normalized.ema20Series, "#38bdf8", "EMA20");
    const ema50Line = addOverlay(showEma50, normalized.ema50Series, "#f59e0b", "EMA50");
    const ema100Line = addOverlay(showEma100, normalized.ema100Series, "#a855f7", "EMA100");
    const ema200Line = addOverlay(showEma200, normalized.ema200Series, "#ec4899", "EMA200");
    const sma20Line = addOverlay(showSma20, normalized.sma20Series, "#22d3ee", "SMA20", LineStyle.Dashed);
    const sma50Line = addOverlay(showSma50, normalized.sma50Series, "#eab308", "SMA50", LineStyle.Dashed);
    const sma200Line = addOverlay(showSma200, normalized.sma200Series, "#f43f5e", "SMA200", LineStyle.Dashed);

    if (showBollinger && normalized.bbUpperSeries.length > 0) {
      addOverlay(true, normalized.bbUpperSeries, "rgba(148, 163, 184, 0.75)", "BB Upper", LineStyle.Dashed);
      addOverlay(true, normalized.bbMiddleSeries, "rgba(148, 163, 184, 0.45)", "BB Mid", LineStyle.Dotted);
      addOverlay(true, normalized.bbLowerSeries, "rgba(148, 163, 184, 0.75)", "BB Lower", LineStyle.Dashed);
    }
    if (showSupertrend && normalized.supertrendSeries.length > 0) {
      addOverlay(true, normalized.supertrendSeries, "#14b8a6", "Supertrend", LineStyle.Solid);
    }

    chart.timeScale().fitContent();

    // Synchronized RSI sub-pane
    let rsiChart: IChartApi | null = null;
    if (showRsi && rsiContainerRef.current && normalized.rsiSeries.length > 0) {
      rsiChart = createChart(rsiContainerRef.current, {
        width: rsiContainerRef.current.clientWidth || container.clientWidth || 640,
        height: 112,
        layout: {
          background: { type: ColorType.Solid, color: bgColor },
          textColor,
          fontFamily: "var(--font-jetbrains-mono), ui-monospace, monospace",
          fontSize: 10,
          attributionLogo: false,
        },
        grid: { vertLines: { color: gridColor }, horzLines: { color: gridColor } },
        rightPriceScale: { borderColor },
        timeScale: { borderColor, timeVisible: !showMacd, secondsVisible: false },
      });
      const rsiLine = rsiChart.addLineSeries({
        color: "#a855f7",
        lineWidth: 2,
        priceLineVisible: false,
        title: "RSI(14)",
      });
      rsiLine.setData(normalized.rsiSeries);
      rsiLine.createPriceLine({
        price: 70,
        color: "rgba(239, 68, 68, 0.45)",
        lineStyle: LineStyle.Dashed,
        lineWidth: 1,
        axisLabelVisible: true,
        title: "OB",
      });
      rsiLine.createPriceLine({
        price: 30,
        color: "rgba(16, 185, 129, 0.45)",
        lineStyle: LineStyle.Dashed,
        lineWidth: 1,
        axisLabelVisible: true,
        title: "OS",
      });
      rsiChart.timeScale().fitContent();
    }

    // Synchronized MACD sub-pane
    let macdChart: IChartApi | null = null;
    if (showMacd && macdContainerRef.current && normalized.macdSeries.length > 0) {
      macdChart = createChart(macdContainerRef.current, {
        width: macdContainerRef.current.clientWidth || container.clientWidth || 640,
        height: 116,
        layout: {
          background: { type: ColorType.Solid, color: bgColor },
          textColor,
          fontFamily: "var(--font-jetbrains-mono), ui-monospace, monospace",
          fontSize: 10,
          attributionLogo: false,
        },
        grid: { vertLines: { color: gridColor }, horzLines: { color: gridColor } },
        rightPriceScale: { borderColor },
        timeScale: { borderColor, timeVisible: true, secondsVisible: false },
      });
      if (normalized.macdHistSeries.length > 0) {
        const hist = macdChart.addHistogramSeries({ priceLineVisible: false });
        hist.setData(normalized.macdHistSeries);
      }
      const mLine = macdChart.addLineSeries({
        color: "#38bdf8",
        lineWidth: 1,
        priceLineVisible: false,
        title: "MACD",
      });
      mLine.setData(normalized.macdSeries);
      if (normalized.macdSigSeries.length > 0) {
        const sLine = macdChart.addLineSeries({
          color: "#f59e0b",
          lineWidth: 1,
          priceLineVisible: false,
          title: "Signal",
        });
        sLine.setData(normalized.macdSigSeries);
      }
      macdChart.timeScale().fitContent();
    }

    // Bidirectional time-scale sync across main + sub-panes
    let syncingRange = false;
    const allCharts = [chart, rsiChart, macdChart].filter(
      (c): c is IChartApi => Boolean(c)
    );
    const rangeUnsubs = allCharts.map((sourceChart) => {
      const handler = (range: { from: number; to: number } | null) => {
        if (!range || syncingRange) return;
        syncingRange = true;
        try {
          for (const target of allCharts) {
            if (target !== sourceChart) {
              target.timeScale().setVisibleLogicalRange(range);
            }
          }
        } finally {
          syncingRange = false;
        }
      };
      sourceChart.timeScale().subscribeVisibleLogicalRangeChange(handler);
      return () => sourceChart.timeScale().unsubscribeVisibleLogicalRangeChange(handler);
    });

    // Initial legend
    const lastCandle = normalized.candles[normalized.candles.length - 1];
    const lastVol = normalized.volumes[normalized.volumes.length - 1];
    if (lastCandle) {
      setLegend({
        open: lastCandle.open,
        high: lastCandle.high,
        low: lastCandle.low,
        close: lastCandle.close,
        volume: lastVol?.value ?? 0,
        ema20: normalized.ema20Series[normalized.ema20Series.length - 1]?.value,
        ema50: normalized.ema50Series[normalized.ema50Series.length - 1]?.value,
        ema100: normalized.ema100Series[normalized.ema100Series.length - 1]?.value,
        ema200: normalized.ema200Series[normalized.ema200Series.length - 1]?.value,
        sma20: normalized.sma20Series[normalized.sma20Series.length - 1]?.value,
        sma50: normalized.sma50Series[normalized.sma50Series.length - 1]?.value,
        sma200: normalized.sma200Series[normalized.sma200Series.length - 1]?.value,
        rsi14: normalized.rsiSeries[normalized.rsiSeries.length - 1]?.value,
        macd: normalized.macdSeries[normalized.macdSeries.length - 1]?.value,
      });
    }

    const candleByTs = new Map<number, CandlestickData<UTCTimestamp>>();
    for (const c of normalized.candles) {
      candleByTs.set(Number(c.time), c);
    }

    chart.subscribeCrosshairMove((param) => {
      if (!param.time) return;
      const tsNum = Number(param.time);
      const c = candleByTs.get(tsNum);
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
      const e100 = ema100Line
        ? (param.seriesData.get(ema100Line) as LineData<UTCTimestamp> | undefined)
        : undefined;
      const e200 = ema200Line
        ? (param.seriesData.get(ema200Line) as LineData<UTCTimestamp> | undefined)
        : undefined;
      const s20 = sma20Line
        ? (param.seriesData.get(sma20Line) as LineData<UTCTimestamp> | undefined)
        : undefined;
      const s50 = sma50Line
        ? (param.seriesData.get(sma50Line) as LineData<UTCTimestamp> | undefined)
        : undefined;
      const s200 = sma200Line
        ? (param.seriesData.get(sma200Line) as LineData<UTCTimestamp> | undefined)
        : undefined;
      setLegend({
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
        volume: v?.value ?? 0,
        ema20: e20?.value,
        ema50: e50?.value,
        ema100: e100?.value,
        ema200: e200?.value,
        sma20: s20?.value,
        sma50: s50?.value,
        sma200: s200?.value,
      });
    });

    chart.subscribeClick((param) => {
      if (
        drawingLineModeRef.current &&
        param.point &&
        onAddHorizontalLineRef.current
      ) {
        const clickedPrice = mainSeries.coordinateToPrice(param.point.y);
        if (clickedPrice !== null && Number.isFinite(clickedPrice) && clickedPrice > 0) {
          onAddHorizontalLineRef.current(Number(clickedPrice.toFixed(2)));
          return;
        }
      }
      if (onSelectTradeRef.current && param.time) {
        const bucket = normalized.tradeByBarTs.get(Number(param.time));
        if (bucket && bucket.length > 0) {
          onSelectTradeRef.current(bucket[0]);
        }
      }
    });

    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) {
        if (entry.contentRect.width > 0) {
          const w = Math.floor(entry.contentRect.width);
          chart.applyOptions({ width: w });
          rsiChart?.applyOptions({ width: w });
          macdChart?.applyOptions({ width: w });
        }
      }
    });
    observer.observe(container);

    return () => {
      rangeUnsubs.forEach((fn) => fn());
      observer.disconnect();
      rsiChart?.remove();
      macdChart?.remove();
      chart.remove();
      chartRef.current = null;
    };
  }, [
    normalized,
    chartType,
    showEma20,
    showEma50,
    showEma100,
    showEma200,
    showSma20,
    showSma50,
    showSma200,
    showBollinger,
    showSupertrend,
    showVolume,
    showRsi,
    showMacd,
    positionLevels,
    horizontalLines,
    theme,
    height,
  ]);

  return (
    <div className="space-y-1.5">
      <div
        className={`relative w-full overflow-hidden rounded-lg border border-subtle bg-surface ${
          drawingLineMode ? "cursor-crosshair ring-1 ring-amber-400/70" : ""
        }`}
      >
        {legend && (
          <div className="pointer-events-none absolute left-3 top-2 z-10 flex flex-wrap items-center gap-x-3 gap-y-0.5 rounded bg-canvas/85 px-2.5 py-1 text-[11px] backdrop-blur-sm num-mono">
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
                  legend.close >= legend.open ? "text-bull" : "text-bear"
                }
              >
                {formatINR(legend.close)}
              </span>
            </span>
            <span className="text-ink-muted">
              Vol <span className="text-ink-primary">{legend.volume.toLocaleString("en-IN")}</span>
            </span>
            {showEma20 && legend.ema20 !== undefined && (
              <span className="text-sky-700 dark:text-sky-400">E20 {legend.ema20.toFixed(1)}</span>
            )}
            {showEma50 && legend.ema50 !== undefined && (
              <span className="text-warn">E50 {legend.ema50.toFixed(1)}</span>
            )}
            {showEma100 && legend.ema100 !== undefined && (
              <span className="text-purple-700 dark:text-purple-400">E100 {legend.ema100.toFixed(1)}</span>
            )}
            {showEma200 && legend.ema200 !== undefined && (
              <span className="text-pink-700 dark:text-pink-400">E200 {legend.ema200.toFixed(1)}</span>
            )}
            {showSma20 && legend.sma20 !== undefined && (
              <span className="text-cyan-700 dark:text-cyan-400">S20 {legend.sma20.toFixed(1)}</span>
            )}
            {showSma50 && legend.sma50 !== undefined && (
              <span className="text-yellow-700 dark:text-yellow-400">S50 {legend.sma50.toFixed(1)}</span>
            )}
            {showSma200 && legend.sma200 !== undefined && (
              <span className="text-bear">S200 {legend.sma200.toFixed(1)}</span>
            )}
          </div>
        )}
        <div ref={containerRef} style={{ height }} className="w-full" />
      </div>

      {showRsi && (
        <div className="relative w-full overflow-hidden rounded-lg border border-subtle bg-surface">
          <div className="pointer-events-none absolute left-2.5 top-1 z-10 font-mono text-[10px] font-semibold text-purple-700 dark:text-purple-400">
            RSI (14)
          </div>
          <div ref={rsiContainerRef} style={{ height: 112 }} className="w-full" />
        </div>
      )}

      {showMacd && (
        <div className="relative w-full overflow-hidden rounded-lg border border-subtle bg-surface">
          <div className="pointer-events-none absolute left-2.5 top-1 z-10 font-mono text-[10px] font-semibold text-sky-700 dark:text-sky-400">
            MACD (12, 26, 9)
          </div>
          <div ref={macdContainerRef} style={{ height: 116 }} className="w-full" />
        </div>
      )}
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
          color: isDark ? "#0f172a" : "#ffffff",
        },
        textColor: isDark ? "#94a3b8" : "#64748b",
        fontFamily: "var(--font-jetbrains-mono), ui-monospace, monospace",
        fontSize: 11,
        attributionLogo: true,
      },
      grid: {
        vertLines: {
          color: isDark ? "rgba(148, 163, 184, 0.12)" : "rgba(15, 23, 42, 0.06)",
        },
        horzLines: {
          color: isDark ? "rgba(148, 163, 184, 0.12)" : "rgba(15, 23, 42, 0.06)",
        },
      },
      rightPriceScale: {
        borderColor: isDark ? "#1e293b" : "#e2e8f0",
      },
      timeScale: {
        borderColor: isDark ? "#1e293b" : "#e2e8f0",
        timeVisible: true,
      },
    });

    const area = chart.addAreaSeries({
      lineColor: isDark ? "#10b981" : "#059669",
      topColor: isDark ? "rgba(16, 185, 129, 0.24)" : "rgba(5, 150, 105, 0.14)",
      bottomColor: isDark ? "rgba(16, 185, 129, 0.02)" : "rgba(5, 150, 105, 0.01)",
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
