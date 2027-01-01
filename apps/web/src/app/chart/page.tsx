"use client";

import React, { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  Activity,
  BookmarkPlus,
  CandlestickChart,
  ChevronDown,
  LineChart,
  Maximize2,
  Minimize2,
  Minus,
  MousePointer2,
  RefreshCw,
  Trash2,
  TrendingUp,
  X,
} from "lucide-react";
import { ErrorBanner } from "@/components/ErrorBanner";
import { ExplainBadge } from "@/components/ExplainBadge";
import { FreshnessBadge } from "@/components/FreshnessBadge";
import {
  PriceChart,
  type HorizontalPriceLine,
} from "@/components/LightweightChart";
import { StockAIReport } from "@/components/StockAIReport";
import { StockSignalCard } from "@/components/StockSignalCard";
import { useWorkspace } from "@/context/WorkspaceContext";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import {
  formatDateTimeIST,
  formatHoldingDuration,
  formatINR,
  formatPct,
  formatSignedINR,
  toNum,
} from "@/lib/format";
import type {
  CandleSeriesResponse,
  ChartTimeframe,
  Exchange,
  PositionView,
  QuoteSnapshot,
  TradeHistoryItem,
  WatchlistRecord,
} from "@/types/api";

type RangePresetId = "1D" | "1W" | "1M" | "3M" | "6M" | "1Y" | "5Y" | "MAX";

const RANGE_PRESETS: Array<{
  id: RangePresetId;
  timeframe: ChartTimeframe;
  bars: number;
}> = [
  { id: "1D", timeframe: "5m", bars: 90 },
  { id: "1W", timeframe: "15m", bars: 140 },
  { id: "1M", timeframe: "1h", bars: 200 },
  { id: "3M", timeframe: "1d", bars: 75 },
  { id: "6M", timeframe: "1d", bars: 135 },
  { id: "1Y", timeframe: "1d", bars: 260 },
  { id: "5Y", timeframe: "1wk", bars: 265 },
  { id: "MAX", timeframe: "1mo", bars: 240 },
];

const HLINE_STORAGE_KEY = "vtl_chart_hlines_v1";

function DedicatedChartInner() {
  const searchParams = useSearchParams();
  const initialSymbol = (searchParams.get("symbol") || "RELIANCE").toUpperCase();
  const initialExchange: Exchange =
    searchParams.get("exchange") === "BSE" ? "BSE" : "NSE";

  const { activePortfolioId, preferences } = useWorkspace();

  // Match the highlighted range preset to the saved default timeframe so the
  // toolbar and the loaded candles always agree ("1d" maps to the 1Y preset).
  const preferredTimeframe = preferences.default_timeframe || "1d";
  const initialPreset =
    (preferredTimeframe === "1d"
      ? RANGE_PRESETS.find((p) => p.id === "1Y")
      : RANGE_PRESETS.find((p) => p.timeframe === preferredTimeframe)) ??
    RANGE_PRESETS.find((p) => p.id === "1Y") ??
    RANGE_PRESETS[0];

  const [symbol, setSymbol] = useState<string>(initialSymbol);
  const [exchange, setExchange] = useState<Exchange>(initialExchange);
  const [activeRange, setActiveRange] = useState<RangePresetId | null>(initialPreset.id);
  const [timeframe, setTimeframe] = useState<ChartTimeframe>(initialPreset.timeframe);
  const [barsCount, setBarsCount] = useState<number>(initialPreset.bars);
  const [chartType, setChartType] = useState<"candlestick" | "line" | "area">(
    "candlestick"
  );

  // Overlays & synchronized panes
  const [showEma20, setShowEma20] = useState(true);
  const [showEma50, setShowEma50] = useState(true);
  const [showEma100, setShowEma100] = useState(false);
  const [showEma200, setShowEma200] = useState(true);
  const [showSma20, setShowSma20] = useState(false);
  const [showSma50, setShowSma50] = useState(false);
  const [showSma200, setShowSma200] = useState(false);
  const [showBollinger, setShowBollinger] = useState(false);
  const [showSupertrend, setShowSupertrend] = useState(false);
  const [showVolume, setShowVolume] = useState(true);
  const [showRsi, setShowRsi] = useState(true);
  const [showMacd, setShowMacd] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [indicatorsOpen, setIndicatorsOpen] = useState(false);
  const indicatorsRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!indicatorsOpen) return;
    const onOutside = (e: MouseEvent) => {
      if (!indicatorsRef.current?.contains(e.target as Node)) {
        setIndicatorsOpen(false);
      }
    };
    document.addEventListener("mousedown", onOutside);
    return () => document.removeEventListener("mousedown", onOutside);
  }, [indicatorsOpen]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setIsFullscreen(false);
        setIndicatorsOpen(false);
      } else if (e.altKey && (e.key === "h" || e.key === "H")) {
        e.preventDefault();
        setDrawingLineMode((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const [drawPreset, setDrawPreset] = useState<{ label: string; color: string }>({
    label: "S/R",
    color: "#f59e0b",
  });

  const [drawingLineMode, setDrawingLineMode] = useState(false);
  const [allHLines, setAllHLines] = useState<Record<string, HorizontalPriceLine[]>>({});

  const [quote, setQuote] = useState<QuoteSnapshot | null>(null);
  const [candles, setCandles] = useState<CandleSeriesResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const [symbolHolding, setSymbolHolding] = useState<PositionView | null>(null);
  const [symbolTrades, setSymbolTrades] = useState<TradeHistoryItem[]>([]);
  const [selectedTradeMarker, setSelectedTradeMarker] =
    useState<TradeHistoryItem | null>(null);
  const [watchlists, setWatchlists] = useState<WatchlistRecord[]>([]);
  const [wlNotice, setWlNotice] = useState<string | null>(null);

  const initialStrategy: "sp1" | "sp2" =
    searchParams.get("strategy") === "sp2" ? "sp2" : "sp1";
  const [activeStrategy, setActiveStrategy] = useState<"sp1" | "sp2">(initialStrategy);

  useEffect(() => {
    const paramSym = searchParams.get("symbol");
    const paramExch = searchParams.get("exchange");
    const paramStrategy = searchParams.get("strategy");
    if (paramSym && paramSym.trim()) setSymbol(paramSym.trim().toUpperCase());
    if (paramExch === "BSE" || paramExch === "NSE") setExchange(paramExch);
    if (paramStrategy === "sp1" || paramStrategy === "sp2") setActiveStrategy(paramStrategy);
  }, [searchParams]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      const raw = window.localStorage.getItem(HLINE_STORAGE_KEY);
      if (raw) setAllHLines(JSON.parse(raw));
    } catch {
      /* ignore */
    }
  }, []);

  const persistHLines = useCallback(
    (next: Record<string, HorizontalPriceLine[]>) => {
      setAllHLines(next);
      if (typeof window !== "undefined") {
        try {
          window.localStorage.setItem(HLINE_STORAGE_KEY, JSON.stringify(next));
        } catch {
          /* ignore */
        }
      }
    },
    []
  );

  const symbolHLines = useMemo(
    () => allHLines[symbol] ?? [],
    [allHLines, symbol]
  );

  const adxSnapshot = useMemo(() => {
    const bars = candles?.bars ?? [];
    if (bars.length < 30) return null;
    const period = 14;
    const trs: number[] = [];
    const plusDMs: number[] = [];
    const minusDMs: number[] = [];
    for (let i = 1; i < bars.length; i += 1) {
      const h = toNum(bars[i].high);
      const l = toNum(bars[i].low);
      const pc = toNum(bars[i - 1].close);
      const ph = toNum(bars[i - 1].high);
      const pl = toNum(bars[i - 1].low);
      trs.push(Math.max(h - l, Math.abs(h - pc), Math.abs(l - pc)));
      const upMove = h - ph;
      const downMove = pl - l;
      plusDMs.push(upMove > downMove && upMove > 0 ? upMove : 0);
      minusDMs.push(downMove > upMove && downMove > 0 ? downMove : 0);
    }
    let trS = trs.slice(0, period).reduce((a, b) => a + b, 0);
    let pS = plusDMs.slice(0, period).reduce((a, b) => a + b, 0);
    let mS = minusDMs.slice(0, period).reduce((a, b) => a + b, 0);
    const dxs: number[] = [];
    let lastPlusDI = 0;
    let lastMinusDI = 0;
    for (let i = period; i < trs.length; i += 1) {
      trS = trS - trS / period + trs[i];
      pS = pS - pS / period + plusDMs[i];
      mS = mS - mS / period + minusDMs[i];
      const pDI = trS > 0 ? (100 * pS) / trS : 0;
      const mDI = trS > 0 ? (100 * mS) / trS : 0;
      lastPlusDI = pDI;
      lastMinusDI = mDI;
      const sum = pDI + mDI;
      dxs.push(sum > 0 ? (100 * Math.abs(pDI - mDI)) / sum : 0);
    }
    if (dxs.length < period) return null;
    let adx = dxs.slice(0, period).reduce((a, b) => a + b, 0) / period;
    for (let i = period; i < dxs.length; i += 1) {
      adx = (adx * (period - 1) + dxs[i]) / period;
    }
    return { adx, plusDI: lastPlusDI, minusDI: lastMinusDI };
  }, [candles?.bars]);

  function handleAddHorizontalLine(price: number) {
    const line: HorizontalPriceLine = {
      id: `${Date.now()}`,
      price,
      label: `${drawPreset.label} ₹${price.toFixed(0)}`,
      color: drawPreset.color,
    };
    persistHLines({
      ...allHLines,
      [symbol]: [...symbolHLines, line].slice(-12),
    });
    setDrawingLineMode(false);
  }

  function handleClearHLines() {
    const next = { ...allHLines };
    delete next[symbol];
    persistHLines(next);
  }

  const loadSeqRef = useRef(0);

  const loadChartData = useCallback(async () => {
    const seq = ++loadSeqRef.current;
    const requestedSymbol = symbol.trim().toUpperCase();
    setLoading(true);
    setError(null);
    // Never show another symbol's (or timeframe's) quote/candles while the new
    // request is in flight or when it fails.
    setQuote((prev) =>
      prev && prev.symbol.toUpperCase() === requestedSymbol ? prev : null
    );
    setCandles((prev) =>
      prev &&
      prev.symbol.toUpperCase() === requestedSymbol &&
      prev.timeframe === timeframe
        ? prev
        : null
    );
    try {
      const [qData, cData] = await Promise.all([
        quantApi.getQuote(symbol, exchange),
        quantApi.getCandles(symbol, timeframe, barsCount, exchange),
      ]);
      if (seq !== loadSeqRef.current) return;
      setQuote(qData);
      setCandles(cData);
    } catch (err) {
      if (seq !== loadSeqRef.current) return;
      setError(err);
      setQuote((prev) =>
        prev && prev.symbol.toUpperCase() === requestedSymbol ? prev : null
      );
      setCandles((prev) =>
        prev &&
        prev.symbol.toUpperCase() === requestedSymbol &&
        prev.timeframe === timeframe
          ? prev
          : null
      );
    } finally {
      if (seq === loadSeqRef.current) setLoading(false);
    }
  }, [symbol, exchange, timeframe, barsCount]);

  useEffect(() => {
    setSelectedTradeMarker(null);
    setWlNotice(null);
    void loadChartData();
  }, [loadChartData]);

  useEffect(() => {
    quantApi.listWatchlists(false).then(setWatchlists).catch(() => {});
  }, []);

  useEffect(() => {
    if (!activePortfolioId) {
      setSymbolHolding(null);
      setSymbolTrades([]);
      return;
    }
    Promise.all([
      quantApi.getPortfolioSummary(activePortfolioId).catch(() => null),
      quantApi.getSymbolTradeHistory(symbol, activePortfolioId).catch(() => null),
    ]).then(([ws, hist]) => {
      const match = ws?.positions.find((p) => p.symbol === symbol) ?? null;
      setSymbolHolding(match);
      setSymbolTrades(hist?.trades ?? []);
    });
  }, [activePortfolioId, symbol]);

  async function handleQuickAddToWatchlist() {
    setWlNotice(null);
    try {
      let targetWlId = watchlists[0]?.id;
      if (!targetWlId) {
        const created = await quantApi.createWatchlist({ name: "Chart Focus" });
        targetWlId = created.id;
        setWatchlists([created]);
      }
      await quantApi.addWatchlistItem(targetWlId, { symbol, exchange });
      setWlNotice(`Added ${symbol} to watchlist`);
      setTimeout(() => setWlNotice(null), 3000);
    } catch {
      setWlNotice("Could not save to watchlist");
    }
  }

  const ltp = toNum(quote?.last_price);
  const dayLow = toNum(quote?.day_low);
  const dayHigh = toNum(quote?.day_high);
  const dayPct =
    dayHigh > dayLow ? Math.min(100, Math.max(0, ((ltp - dayLow) / (dayHigh - dayLow)) * 100)) : 50;
  const w52Low = toNum(quote?.week52_low);
  const w52High = toNum(quote?.week52_high);
  const w52Pct =
    w52High > w52Low ? Math.min(100, Math.max(0, ((ltp - w52Low) / (w52High - w52Low)) * 100)) : 50;
  const latestInd = candles?.indicators?.[candles.indicators.length - 1];

  const positionLevels = useMemo(() => {
    if (!symbolHolding) return undefined;
    return {
      avgEntry: toNum(symbolHolding.avg_entry_price),
      stopLoss: symbolHolding.planned_sl ? toNum(symbolHolding.planned_sl) : null,
      target: symbolHolding.planned_target ? toNum(symbolHolding.planned_target) : null,
    };
  }, [symbolHolding]);

  const latestBar = candles?.bars?.[candles.bars.length - 1];
  const latestOpen = latestBar ? toNum(latestBar.open) : 0;
  const latestHigh = latestBar ? toNum(latestBar.high) : dayHigh;
  const latestLow = latestBar ? toNum(latestBar.low) : dayLow;
  const latestClose = latestBar ? toNum(latestBar.close) : ltp;

  const indicatorItems = [
    { label: "EMA 20", active: showEma20, toggle: () => setShowEma20((v) => !v) },
    { label: "EMA 50", active: showEma50, toggle: () => setShowEma50((v) => !v) },
    { label: "EMA 100", active: showEma100, toggle: () => setShowEma100((v) => !v) },
    { label: "EMA 200", active: showEma200, toggle: () => setShowEma200((v) => !v) },
    { label: "SMA 20", active: showSma20, toggle: () => setShowSma20((v) => !v) },
    { label: "SMA 50", active: showSma50, toggle: () => setShowSma50((v) => !v) },
    { label: "SMA 200", active: showSma200, toggle: () => setShowSma200((v) => !v) },
    { label: "Bollinger Bands (20)", active: showBollinger, toggle: () => setShowBollinger((v) => !v) },
    { label: "Supertrend", active: showSupertrend, toggle: () => setShowSupertrend((v) => !v) },
    { label: "Volume", active: showVolume, toggle: () => setShowVolume((v) => !v) },
    { label: "RSI (14)", active: showRsi, toggle: () => setShowRsi((v) => !v) },
    { label: "MACD", active: showMacd, toggle: () => setShowMacd((v) => !v) },
  ];

  const activeIndicatorCount = indicatorItems.filter((i) => i.active).length;

  return (
    <div className="space-y-3">
      <ErrorBanner error={error} onRetry={loadChartData} />

      {/* TradingView-Style Unified Chart Terminal Frame */}
      <div
        className={cn(
          "overflow-hidden rounded-xl border border-subtle bg-surface shadow-sm",
          isFullscreen && "fixed inset-0 z-50 flex flex-col rounded-none border-0 bg-canvas"
        )}
      >
        {/* Top Compact Toolbar */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-subtle bg-surface px-3 py-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1.5 pr-2 border-r border-subtle">
              <span className="font-mono text-sm font-bold text-ink-primary">
                {symbol}
              </span>
              <span className="rounded border border-subtle bg-elevated px-1.5 py-0.5 text-[9.5px] font-semibold text-ink-muted">
                {exchange}
              </span>
            </div>

            <select
              aria-label="Candle interval"
              value={timeframe}
              onChange={(e) => {
                const tf = e.target.value as ChartTimeframe;
                setActiveRange(null);
                setTimeframe(tf);
                setBarsCount(tf === "1d" ? 260 : tf === "1wk" || tf === "1mo" ? 240 : 180);
              }}
              className="rounded-md border border-transparent bg-transparent px-1.5 py-1 font-mono text-xs font-semibold text-ink-primary hover:bg-elevated focus:border-brand focus:outline-none"
            >
              <option value="1h">1h</option>
              <option value="1d">D</option>
              <option value="1wk">W</option>
              <option value="1mo">M</option>
            </select>

            <div className="h-4 w-px bg-subtle" />

            <div className="inline-flex items-center rounded-md bg-elevated/60 p-0.5">
              <button
                type="button"
                onClick={() => setChartType("candlestick")}
                className={cn(
                  "rounded p-1 transition",
                  chartType === "candlestick"
                    ? "bg-brand/20 text-brand"
                    : "text-ink-muted hover:text-ink-primary"
                )}
                title="Candlestick"
              >
                <CandlestickChart className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setChartType("line")}
                className={cn(
                  "rounded p-1 transition",
                  chartType === "line"
                    ? "bg-brand/20 text-brand"
                    : "text-ink-muted hover:text-ink-primary"
                )}
                title="Line"
              >
                <LineChart className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setChartType("area")}
                className={cn(
                  "rounded p-1 transition",
                  chartType === "area"
                    ? "bg-brand/20 text-brand"
                    : "text-ink-muted hover:text-ink-primary"
                )}
                title="Area"
              >
                <TrendingUp className="h-3.5 w-3.5" />
              </button>
            </div>

            <div className="h-4 w-px bg-subtle" />

            {/* Indicators Dropdown */}
            <div className="relative" ref={indicatorsRef}>
              <button
                type="button"
                onClick={() => setIndicatorsOpen((o) => !o)}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs font-medium transition",
                  indicatorsOpen
                    ? "bg-brand/15 text-brand"
                    : "text-ink-secondary hover:bg-elevated hover:text-ink-primary"
                )}
              >
                <Activity className="h-3.5 w-3.5" />
                <span>Indicators</span>
                <span className="rounded bg-elevated px-1 font-mono text-[10px] text-ink-muted">
                  {activeIndicatorCount}
                </span>
                <ChevronDown className="h-3 w-3 opacity-70" />
              </button>

              {indicatorsOpen && (
                <div className="absolute left-0 top-full z-40 mt-1.5 w-56 rounded-xl border border-subtle bg-surface p-2 shadow-2xl">
                  <div className="mb-1.5 px-2 text-[10px] font-bold uppercase tracking-wider text-ink-muted">
                    Overlays &amp; Oscillators
                  </div>
                  <div className="space-y-0.5">
                    {indicatorItems.map((ind) => (
                      <button
                        key={ind.label}
                        type="button"
                        onClick={ind.toggle}
                        className={cn(
                          "flex w-full items-center justify-between rounded-md px-2 py-1.5 text-xs transition",
                          ind.active
                            ? "bg-brand/12 font-semibold text-brand"
                            : "text-ink-secondary hover:bg-elevated hover:text-ink-primary"
                        )}
                      >
                        <span>{ind.label}</span>
                        <span
                          className={cn(
                            "h-2 w-2 rounded-full",
                            ind.active ? "bg-brand" : "bg-subtle"
                          )}
                        />
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            {wlNotice && (
              <span className="text-[11px] font-medium text-bull">{wlNotice}</span>
            )}
            <button
              type="button"
              onClick={() => void handleQuickAddToWatchlist()}
              title="Add to Watchlist"
              className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-ink-secondary hover:bg-elevated hover:text-brand"
            >
              <BookmarkPlus className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Watchlist</span>
            </button>
            <button
              type="button"
              onClick={() => void loadChartData()}
              disabled={loading}
              title="Refresh chart data"
              className="rounded-md p-1.5 text-ink-secondary hover:bg-elevated hover:text-ink-primary"
            >
              <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
            </button>
            <button
              type="button"
              onClick={() => setIsFullscreen((f) => !f)}
              title={isFullscreen ? "Exit full screen (Esc)" : "Full screen chart"}
              className="rounded-md p-1.5 text-ink-secondary hover:bg-elevated hover:text-brand"
            >
              {isFullscreen ? (
                <Minimize2 className="h-3.5 w-3.5" />
              ) : (
                <Maximize2 className="h-3.5 w-3.5" />
              )}
            </button>
          </div>
        </div>

        {/* Body: Left Tool Rail (with BUY / SELL toggle) + Main Chart Canvas */}
        <div className={cn("flex min-h-0", isFullscreen && "flex-1")}>
          {/* Left Vertical Drawing & Trade Toggle Rail */}
          <div className="flex w-12 shrink-0 flex-col items-center gap-1.5 border-r border-subtle bg-surface py-2">
            {/* BUY / SELL Quick Toggle on Left Side */}
            <Link
              href={`/desk?symbol=${encodeURIComponent(symbol)}&exchange=${exchange}&side=BUY`}
              title={`Buy ${symbol}`}
              className="flex h-8 w-9 items-center justify-center rounded-md bg-emerald-500/15 text-[10px] font-extrabold text-bull transition hover:bg-emerald-500 hover:text-white"
            >
              B
            </Link>
            <Link
              href={`/desk?symbol=${encodeURIComponent(symbol)}&exchange=${exchange}&side=SELL`}
              title={`Sell ${symbol}`}
              className="flex h-8 w-9 items-center justify-center rounded-md bg-rose-500/15 text-[10px] font-extrabold text-bear transition hover:bg-rose-500 hover:text-white"
            >
              S
            </Link>

            <div className="my-1 h-px w-7 bg-subtle" />

            {/* Cursor / Crosshair */}
            <button
              type="button"
              onClick={() => setDrawingLineMode(false)}
              title="Crosshair / Cursor"
              aria-label="Crosshair cursor"
              className={cn(
                "flex h-8 w-8 items-center justify-center rounded-md transition",
                !drawingLineMode
                  ? "bg-brand/15 text-brand"
                  : "text-ink-muted hover:bg-elevated hover:text-ink-primary"
              )}
            >
              <MousePointer2 className="h-4 w-4" />
            </button>

            {/* Horizontal Line Tool (Alt+H) */}
            <button
              type="button"
              onClick={() => setDrawingLineMode((v) => !v)}
              title={`Horizontal Line (${drawPreset.label}) — Alt+H`}
              aria-label="Horizontal Line tool"
              className={cn(
                "flex h-8 w-8 items-center justify-center rounded-md transition",
                drawingLineMode
                  ? "bg-amber-500/20 text-warn"
                  : "text-ink-muted hover:bg-elevated hover:text-ink-primary"
              )}
            >
              <Minus className="h-4 w-4" />
            </button>

            {/* Clear Lines */}
            {symbolHLines.length > 0 && (
              <button
                type="button"
                onClick={handleClearHLines}
                title={`Clear ${symbolHLines.length} drawn line(s)`}
                aria-label="Clear drawn lines"
                className="flex h-8 w-8 items-center justify-center rounded-md text-bear hover:bg-rose-500/15"
              >
                <Trash2 className="h-4 w-4" />
              </button>
            )}
          </div>

          {/* Chart Canvas Area */}
          <div className="relative min-w-0 flex-1 bg-canvas">
            {/* Floating Top-Left OHLC Symbol Legend Overlay */}
            <div className="pointer-events-none absolute left-3 top-2 z-10 flex flex-col gap-0.5">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="font-mono text-sm font-bold text-ink-primary">
                  {quote?.company_name || symbol}
                </span>
                <span className="rounded bg-elevated/90 px-1.5 py-0.5 text-[10px] font-semibold text-warn">
                  {exchange}
                </span>
                {quote && (
                  <FreshnessBadge tier={quote.freshness_tier} source={quote.source} compact />
                )}
              </div>
              {quote && (
                <div className="num-mono flex flex-wrap items-center gap-2 text-[11px]">
                  <span className="text-ink-muted">
                    O <span className="text-bull">{latestOpen.toFixed(2)}</span>
                  </span>
                  <span className="text-ink-muted">
                    H <span className="text-bull">{latestHigh.toFixed(2)}</span>
                  </span>
                  <span className="text-ink-muted">
                    L <span className="text-bear">{latestLow.toFixed(2)}</span>
                  </span>
                  <span className="text-ink-muted">
                    C{" "}
                    <span
                      className={cn(
                        toNum(quote.change) >= 0 ? "text-bull" : "text-bear"
                      )}
                    >
                      {latestClose.toFixed(2)}
                    </span>
                  </span>
                  <span
                    className={cn(
                      "font-semibold",
                      toNum(quote.change) >= 0 ? "text-bull" : "text-bear"
                    )}
                  >
                    {formatPct(quote.change_pct)}
                  </span>
                </div>
              )}
              {drawingLineMode && (
                <span className="mt-1 inline-flex w-fit items-center gap-1 rounded bg-amber-500/20 px-2 py-0.5 text-[10px] font-semibold text-warn">
                  Click chart to place {drawPreset.label} line
                </span>
              )}
            </div>

            {candles && candles.bars.length > 0 ? (
              <PriceChart
                bars={candles.bars}
                indicators={candles.indicators}
                chartType={chartType}
                showEma20={showEma20}
                showEma50={showEma50}
                showEma100={showEma100}
                showEma200={showEma200}
                showSma20={showSma20}
                showSma50={showSma50}
                showSma200={showSma200}
                showBollinger={showBollinger}
                showSupertrend={showSupertrend}
                showVolume={showVolume}
                showRsi={showRsi}
                showMacd={showMacd}
                trades={symbolTrades}
                positionLevels={positionLevels}
                horizontalLines={symbolHLines}
                drawingLineMode={drawingLineMode}
                onAddHorizontalLine={handleAddHorizontalLine}
                onSelectTrade={setSelectedTradeMarker}
                height={isFullscreen ? 680 : 540}
              />
            ) : (
              <div className="flex h-[540px] items-center justify-center text-xs text-ink-muted">
                {loading
                  ? `Loading ${symbol} (${timeframe}) OHLCV chart...`
                  : "No candle bars available."}
              </div>
            )}
          </div>
        </div>

        {/* Bottom Range Bar */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-subtle bg-surface px-3 py-1.5 text-[11px]">
          <div className="flex flex-wrap items-center gap-1">
            {RANGE_PRESETS.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => {
                  setActiveRange(p.id);
                  setTimeframe(p.timeframe);
                  setBarsCount(p.bars);
                }}
                className={cn(
                  "rounded px-2 py-0.5 font-mono font-semibold transition",
                  activeRange === p.id
                    ? "bg-brand/15 text-brand"
                    : "text-ink-muted hover:bg-elevated hover:text-ink-primary"
                )}
              >
                {p.id}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[10.5px] text-ink-muted">
            {adxSnapshot && (
              <span
                title="+DI vs -DI trend strength (Wilder ADX 14)"
                className={cn(
                  "rounded border px-1.5 py-0.5 font-mono font-semibold",
                  adxSnapshot.adx >= 25
                    ? "border-emerald-500/40 bg-emerald-500/10 text-bull"
                    : adxSnapshot.adx >= 20
                      ? "border-amber-500/40 bg-amber-500/10 text-warn"
                      : "border-subtle bg-elevated text-ink-muted"
                )}
              >
                ADX(14) {adxSnapshot.adx.toFixed(1)} ·{" "}
                {adxSnapshot.plusDI >= adxSnapshot.minusDI ? "+DI" : "-DI"}
              </span>
            )}
            <span className="hidden sm:inline">
              Alt+H: Horizontal Line · {formatDateTimeIST(quote?.quote_ts)}
            </span>
          </div>
        </div>

        {selectedTradeMarker && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-brand/40 bg-brand/10 px-3 py-2 text-xs">
            <div>
              <span
                className={cn(
                  "font-bold",
                  selectedTradeMarker.side === "BUY" ? "text-bull" : "text-bear"
                )}
              >
                {selectedTradeMarker.side} {toNum(selectedTradeMarker.quantity)} {selectedTradeMarker.symbol}
              </span>{" "}
              @ <span className="num-mono font-semibold">{formatINR(selectedTradeMarker.execution_price)}</span>{" "}
              <span className="text-ink-muted">
                · {formatDateTimeIST(selectedTradeMarker.executed_at)}
                {selectedTradeMarker.holding_period_label
                  ? ` · Held ${selectedTradeMarker.holding_period_label}`
                  : ""}
              </span>
              {selectedTradeMarker.side === "SELL" && (
                <span
                  className={cn(
                    "ml-2 num-mono font-bold",
                    toNum(selectedTradeMarker.realized_net_pnl) >= 0
                      ? "text-bull"
                      : "text-bear"
                  )}
                >
                  {formatSignedINR(selectedTradeMarker.realized_net_pnl)} (
                  {formatPct(selectedTradeMarker.pnl_pct)})
                </span>
              )}
            </div>
            <button
              type="button"
              onClick={() => setSelectedTradeMarker(null)}
              className="text-ink-muted hover:text-ink-primary"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}
      </div>

      {/* Strategy Analysis Panel: S&P1 (default) and S&P2 toggle */}
      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2 px-0.5">
          <div className="inline-flex rounded-lg border border-subtle bg-elevated p-0.5 text-xs font-semibold">
            <button
              type="button"
              onClick={() => setActiveStrategy("sp1")}
              className={cn(
                "rounded-md px-3 py-1 transition",
                activeStrategy === "sp1"
                  ? "bg-brand text-white shadow-sm"
                  : "text-ink-secondary hover:text-ink-primary"
              )}
            >
              S&amp;P1 · AI Stock Analyst
            </button>
            <button
              type="button"
              onClick={() => setActiveStrategy("sp2")}
              className={cn(
                "rounded-md px-3 py-1 transition",
                activeStrategy === "sp2"
                  ? "bg-brand text-white shadow-sm"
                  : "text-ink-secondary hover:text-ink-primary"
              )}
            >
              S&amp;P2 · Swing &amp; Positional Signals
            </button>
          </div>
          <div className="flex items-center gap-2 text-[11px] text-ink-muted">
            <Link
              href={`/${activeStrategy}?symbol=${encodeURIComponent(symbol)}&exchange=${exchange}`}
              className="font-medium text-brand hover:underline"
            >
              Open {activeStrategy === "sp1" ? "S&P1" : "S&P2"} full view →
            </Link>
          </div>
        </div>

        {activeStrategy === "sp1" ? (
          <StockAIReport symbol={symbol} exchange={exchange} />
        ) : (
          <StockSignalCard symbol={symbol} exchange={exchange} />
        )}
      </div>

      {/* Active Position Card for This Charted Stock */}
      {symbolHolding && (
        <div className="panel p-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="inline-flex items-center gap-1">
                <span className="font-bold text-ink-primary">
                  Your Active Holding in {symbolHolding.symbol}:
                </span>
              </span>{" "}
              <span className="num-mono">
                {toNum(symbolHolding.quantity)} shares @ Avg {formatINR(symbolHolding.avg_entry_price)}
              </span>
              <span className="ml-2 text-ink-muted">
                ·{" "}
                {
                  formatHoldingDuration(
                    symbolHolding.days_held,
                    symbolHolding.intended_holding_months
                  ).heldLabel
                }
              </span>
            </div>
            <div className="flex items-center gap-3">
              <span
                className={cn(
                  "num-mono font-bold",
                  toNum(symbolHolding.unrealized_pnl) >= 0 ? "text-bull" : "text-bear"
                )}
              >
                {formatSignedINR(symbolHolding.unrealized_pnl)} ({formatPct(symbolHolding.unrealized_pct)})
              </span>
              <Link
                href="/holdings"
                className="font-semibold text-brand hover:underline"
              >
                View All My Holdings →
              </Link>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function ChartPage() {
  return (
    <Suspense
      fallback={
        <div className="panel p-8 text-center text-xs text-ink-muted">
          Loading Chart Workstation...
        </div>
      }
    >
      <DedicatedChartInner />
    </Suspense>
  );
}
