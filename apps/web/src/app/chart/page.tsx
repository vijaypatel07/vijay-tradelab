"use client";

import React, { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  BookmarkPlus,
  CandlestickChart,
  LineChart,
  Maximize2,
  Minimize2,
  Minus,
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

  useEffect(() => {
    if (!isFullscreen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setIsFullscreen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isFullscreen]);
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

  return (
    <div className="space-y-3">
      <ErrorBanner error={error} onRetry={loadChartData} />

      {/* Active Quote & Range Summary Bar */}
      <div className="panel p-3.5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="font-mono text-xl font-bold text-ink-primary">{symbol}</h2>
              <span className="rounded border border-subtle bg-elevated px-2 py-0.5 text-[10px] font-medium text-ink-secondary">
                {exchange}
              </span>
              {quote?.sector && (
                <span className="rounded bg-brand/10 px-2 py-0.5 text-[10px] font-medium text-brand">
                  {quote.sector}
                </span>
              )}
              {quote && <FreshnessBadge tier={quote.freshness_tier} source={quote.source} />}
              <button
                type="button"
                onClick={() => void handleQuickAddToWatchlist()}
                className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2 py-0.5 text-[10px] text-ink-secondary hover:border-brand/50 hover:text-brand"
              >
                <BookmarkPlus className="h-3 w-3" />
                + Watchlist
              </button>
              {wlNotice && (
                <span className="text-[11px] font-medium text-bull">{wlNotice}</span>
              )}
            </div>
            <p className="mt-0.5 text-xs text-ink-muted">
              {quote?.company_name || (error ? "Price unavailable — retry below" : "Loading symbol details...")} · Updated IST {formatDateTimeIST(quote?.quote_ts)}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div className="text-right">
              <div className="num-mono text-2xl font-bold text-ink-primary">
                {quote ? formatINR(quote.last_price) : "—"}
              </div>
              {quote && (
                <div
                  className={cn(
                    "num-mono text-xs font-semibold",
                    toNum(quote.change) >= 0 ? "text-bull" : "text-bear"
                  )}
                >
                  {toNum(quote.change) >= 0 ? "+" : ""}
                  {toNum(quote.change).toFixed(2)} ({formatPct(quote.change_pct)})
                </div>
              )}
            </div>

            <div className="flex items-center gap-1.5">
              <Link
                href={`/desk?symbol=${encodeURIComponent(symbol)}&exchange=${exchange}&side=BUY`}
                className="rounded-md bg-emerald-500 px-4 py-2 text-xs font-bold text-white hover:bg-emerald-400"
              >
                BUY
              </Link>
              <Link
                href={`/desk?symbol=${encodeURIComponent(symbol)}&exchange=${exchange}&side=SELL`}
                className="rounded-md bg-rose-500 px-4 py-2 text-xs font-bold text-white hover:bg-rose-400"
              >
                SELL
              </Link>
              <button
                type="button"
                onClick={() => void loadChartData()}
                disabled={loading}
                className="rounded border border-subtle bg-elevated p-2 text-ink-secondary hover:text-ink-primary"
                title="Refresh chart data"
              >
                <RefreshCw className={cn("h-4 w-4", loading && "animate-spin")} />
              </button>
            </div>
          </div>
        </div>

        {/* Ranges + Indicators Telemetry */}
        <div className="mt-3 grid grid-cols-1 gap-3 border-t border-subtle pt-3 md:grid-cols-3">
          <div>
            <div className="flex items-center justify-between gap-1 text-[10px] text-ink-muted num-mono">
              <span className="inline-flex items-center gap-1">
                <span>Day L: {dayLow > 0 ? formatINR(dayLow) : "—"}</span>
              </span>
              <span>Day H: {dayHigh > 0 ? formatINR(dayHigh) : "—"}</span>
            </div>
            <div className="relative mt-1 h-1.5 rounded-full bg-elevated">
              <div
                className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border border-canvas bg-brand"
                style={{ left: `${dayPct}%` }}
              />
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between gap-1 text-[10px] text-ink-muted num-mono">
              <span className="inline-flex items-center gap-1">
                <span>52W L: {w52Low > 0 ? formatINR(w52Low) : "—"}</span>
              </span>
              <span>52W H: {w52High > 0 ? formatINR(w52High) : "—"}</span>
            </div>
            <div className="relative mt-1 h-1.5 rounded-full bg-elevated">
              <div
                className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border border-canvas bg-emerald-400"
                style={{ left: `${w52Pct}%` }}
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5 text-[11px] num-mono">
            {latestInd && (
              <>
                <span className="rounded bg-elevated px-2 py-0.5 text-sky-700 dark:text-sky-400">
                  E20: {latestInd.ema20 ? toNum(latestInd.ema20).toFixed(1) : "—"}
                </span>
                <span className="rounded bg-elevated px-2 py-0.5 text-warn">
                  E50: {latestInd.ema50 ? toNum(latestInd.ema50).toFixed(1) : "—"}
                </span>
                <span className="inline-flex items-center rounded bg-elevated px-2 py-0.5 text-ink-primary">
                  RSI: {latestInd.rsi14 ? toNum(latestInd.rsi14).toFixed(1) : "—"}
                  <ExplainBadge topic="rsi" />
                </span>
                <span className="rounded bg-elevated px-2 py-0.5 text-ink-secondary">
                  S200: {latestInd.sma200 ? toNum(latestInd.sma200).toFixed(1) : "—"}
                </span>
              </>
            )}
          </div>
        </div>
      </div>

      {/* Main Full-Width Interactive Chart Panel */}
      <div className="panel p-3.5 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5">
            <div className="inline-flex flex-wrap rounded border border-subtle bg-elevated p-0.5 text-[11px]">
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
                    "rounded px-2.5 py-0.5 font-mono font-semibold transition",
                    activeRange === p.id
                      ? "bg-brand text-white"
                      : "text-ink-secondary hover:text-ink-primary"
                  )}
                >
                  {p.id}
                </button>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Candle interval"
              value={timeframe}
              onChange={(e) => {
                const tf = e.target.value as ChartTimeframe;
                setActiveRange(null);
                setTimeframe(tf);
                setBarsCount(tf === "1d" ? 260 : tf === "1wk" || tf === "1mo" ? 240 : 180);
              }}
              className="input-terminal py-1 pl-2 pr-6 font-mono text-xs"
            >
              <option value="5m">5m</option>
              <option value="15m">15m</option>
              <option value="1h">1h</option>
              <option value="1d">1D</option>
              <option value="1wk">1W</option>
              <option value="1mo">1M</option>
            </select>

            <div className="inline-flex rounded border border-subtle bg-elevated p-0.5">
              <button
                type="button"
                onClick={() => setChartType("candlestick")}
                className={cn(
                  "rounded px-2 py-1",
                  chartType === "candlestick" ? "bg-brand text-white" : "text-ink-muted"
                )}
                title="Candlestick"
              >
                <CandlestickChart className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setChartType("line")}
                className={cn(
                  "rounded px-2 py-1",
                  chartType === "line" ? "bg-brand text-white" : "text-ink-muted"
                )}
                title="Line"
              >
                <LineChart className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setChartType("area")}
                className={cn(
                  "rounded px-2 py-1",
                  chartType === "area" ? "bg-brand text-white" : "text-ink-muted"
                )}
                title="Area"
              >
                <TrendingUp className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>

        {/* Indicator & S/R Toolbar */}
        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <div className="flex flex-wrap items-center gap-1">
            {[
              { label: "EMA20", active: showEma20, toggle: () => setShowEma20((v) => !v), cls: "border-sky-500/40 bg-sky-500/15 text-sky-700 dark:text-sky-400" },
              { label: "EMA50", active: showEma50, toggle: () => setShowEma50((v) => !v), cls: "border-amber-500/40 bg-amber-500/15 text-warn" },
              { label: "EMA100", active: showEma100, toggle: () => setShowEma100((v) => !v), cls: "border-purple-500/40 bg-purple-500/15 text-purple-700 dark:text-purple-400" },
              { label: "EMA200", active: showEma200, toggle: () => setShowEma200((v) => !v), cls: "border-pink-500/40 bg-pink-500/15 text-pink-700 dark:text-pink-400" },
              { label: "SMA20", active: showSma20, toggle: () => setShowSma20((v) => !v), cls: "border-cyan-500/40 bg-cyan-500/15 text-cyan-700 dark:text-cyan-400" },
              { label: "SMA50", active: showSma50, toggle: () => setShowSma50((v) => !v), cls: "border-yellow-500/40 bg-yellow-500/15 text-yellow-700 dark:text-yellow-400" },
              { label: "SMA200", active: showSma200, toggle: () => setShowSma200((v) => !v), cls: "border-rose-500/40 bg-rose-500/15 text-bear" },
              { label: "BB(20)", active: showBollinger, toggle: () => setShowBollinger((v) => !v), cls: "border-slate-400/40 bg-slate-400/15 text-ink-primary" },
              { label: "Supertrend", active: showSupertrend, toggle: () => setShowSupertrend((v) => !v), cls: "border-teal-500/40 bg-teal-500/15 text-teal-600 dark:text-teal-300" },
              { label: "Volume", active: showVolume, toggle: () => setShowVolume((v) => !v), cls: "border-emerald-500/40 bg-emerald-500/15 text-bull" },
              { label: "RSI(14)", active: showRsi, toggle: () => setShowRsi((v) => !v), cls: "border-purple-500/40 bg-purple-500/15 text-purple-700 dark:text-purple-300" },
              { label: "MACD", active: showMacd, toggle: () => setShowMacd((v) => !v), cls: "border-sky-500/40 bg-sky-500/15 text-sky-700 dark:text-sky-300" },
            ].map((ind) => (
              <button
                key={ind.label}
                type="button"
                onClick={ind.toggle}
                className={cn(
                  "rounded border px-2 py-0.5 font-medium transition",
                  ind.active ? ind.cls : "border-subtle text-ink-muted hover:text-ink-primary"
                )}
              >
                {ind.label}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {adxSnapshot && (
              <span
                title="+DI vs -DI trend strength (Wilder ADX 14)"
                className={cn(
                  "rounded border px-2 py-0.5 font-mono text-[10px] font-bold",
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
            <select
              aria-label="Drawing line type"
              value={drawPreset.label}
              onChange={(e) => {
                const map: Record<string, string> = {
                  Support: "#22c55e",
                  Resistance: "#ef4444",
                  Entry: "#3b82f6",
                  "Stop-Loss": "#f59e0b",
                  "S/R": "#f59e0b",
                };
                const lbl = e.target.value;
                setDrawPreset({ label: lbl, color: map[lbl] ?? "#f59e0b" });
              }}
              className="rounded border border-subtle bg-elevated px-1.5 py-0.5 text-[10.5px] text-ink-primary"
            >
              <option value="S/R">S/R</option>
              <option value="Support">Support</option>
              <option value="Resistance">Resistance</option>
              <option value="Entry">Entry</option>
              <option value="Stop-Loss">Stop-Loss</option>
            </select>
            <button
              type="button"
              onClick={() => setDrawingLineMode((v) => !v)}
              className={cn(
                "inline-flex items-center gap-1 rounded border px-2.5 py-0.5 font-medium",
                drawingLineMode
                  ? "border-amber-400 bg-amber-500/20 text-warn"
                  : "border-subtle bg-elevated text-ink-secondary hover:text-ink-primary"
              )}
            >
              <Minus className="h-3 w-3" />
              {drawingLineMode ? `Click Price (${drawPreset.label})` : "Draw Line"}
            </button>
            <button
              type="button"
              onClick={() => setIsFullscreen((f) => !f)}
              title={isFullscreen ? "Exit full screen" : "Full screen chart"}
              className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2 py-0.5 text-ink-secondary hover:border-brand/50 hover:text-brand"
            >
              {isFullscreen ? <Minimize2 className="h-3 w-3" /> : <Maximize2 className="h-3 w-3" />}
            </button>
            {symbolHLines.length > 0 && (
              <button
                type="button"
                onClick={handleClearHLines}
                className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2 py-0.5 text-bear hover:border-rose-500/40"
              >
                <Trash2 className="h-3 w-3" /> Clear {symbolHLines.length}
              </button>
            )}
          </div>
        </div>

        <div
          className={cn(
            isFullscreen &&
              "fixed inset-0 z-50 flex flex-col bg-canvas p-4"
          )}
        >
          {isFullscreen && (
            <div className="mb-2 flex items-center justify-between">
              <span className="font-mono text-sm font-extrabold text-ink-primary">
                {symbol} · {timeframe} · Full Screen
              </span>
              <button
                type="button"
                onClick={() => setIsFullscreen(false)}
                className="inline-flex items-center gap-1 rounded-lg border border-subtle bg-surface px-3 py-1 text-xs font-bold text-ink-primary hover:border-brand/50"
              >
                <Minimize2 className="h-3.5 w-3.5" /> Exit
              </button>
            </div>
          )}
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
            height={isFullscreen ? 680 : 500}
          />
        ) : (
          <div className="flex h-[500px] items-center justify-center rounded-lg border border-dashed border-subtle text-xs text-ink-muted">
            {loading ? `Loading ${symbol} (${timeframe}) OHLCV chart...` : "No candle bars available."}
          </div>
        )}
        </div>

        {selectedTradeMarker && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-brand/40 bg-brand/10 px-3 py-2 text-xs">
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
