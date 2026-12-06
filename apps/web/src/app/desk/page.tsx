"use client";

import React, { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  Calculator,
  CheckCircle2,
  GripVertical,
  Pin,
  RefreshCw,
  Search,
  ShieldCheck,
  Star,
} from "lucide-react";
import { ErrorBanner } from "@/components/ErrorBanner";
import { ExplainBadge } from "@/components/ExplainBadge";
import { FreshnessBadge, OrderStatusBadge } from "@/components/FreshnessBadge";
import { PriceChart } from "@/components/LightweightChart";
import { useWorkspace } from "@/context/WorkspaceContext";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import {
  calculateRiskPositionQty,
  calculateRiskReward,
  formatDateTimeIST,
  formatINR,
  formatPct,
  generateIdempotencyKey,
  toNum,
  validateOrderInput,
} from "@/lib/format";
import { reorderItems } from "@/lib/workspacePrefs";
import type {
  CandleSeriesResponse,
  EmotionalState,
  Exchange,
  OrderPreviewResponse,
  OrderRecord,
  OrderSide,
  OrderType,
  QuoteSnapshot,
  Segment,
  StrategyRecord,
  SymbolSearchItem,
} from "@/types/api";

const CORE_WATCHLIST: SymbolSearchItem[] = [
  { symbol: "RELIANCE", exchange: "NSE", company_name: "Reliance Industries", sector: "Energy" },
  { symbol: "TCS", exchange: "NSE", company_name: "Tata Consultancy Services", sector: "IT" },
  { symbol: "INFY", exchange: "NSE", company_name: "Infosys", sector: "IT" },
  { symbol: "HDFCBANK", exchange: "NSE", company_name: "HDFC Bank", sector: "Financials" },
  { symbol: "ICICIBANK", exchange: "NSE", company_name: "ICICI Bank", sector: "Financials" },
  { symbol: "SBIN", exchange: "NSE", company_name: "State Bank of India", sector: "Financials" },
  { symbol: "TATAMOTORS", exchange: "NSE", company_name: "Tata Motors", sector: "Auto" },
  { symbol: "ITC", exchange: "NSE", company_name: "ITC Ltd", sector: "FMCG" },
  { symbol: "BHARTIARTL", exchange: "NSE", company_name: "Bharti Airtel", sector: "Telecom" },
  { symbol: "LT", exchange: "NSE", company_name: "Larsen & Toubro", sector: "Infra" },
];

const EMOTIONS: EmotionalState[] = [
  "CALM",
  "CONFIDENT",
  "HESITANT",
  "FOMO",
  "FEARFUL",
  "REVENGE",
];

const PRE_MISTAKE_FLAGS = [
  "Chasing Extended Move",
  "No Planned Stop",
  "Oversized Position",
  "Counter-Trend Impulse",
];

function TradeDeskInner() {
  const searchParams = useSearchParams();
  const initialSymbol = (searchParams.get("symbol") || "RELIANCE").toUpperCase();
  const initialExchange =
    searchParams.get("exchange") === "BSE" ? "BSE" : "NSE";

  const {
    activePortfolioId,
    activePortfolio,
    refreshPortfolios,
    preferences,
    updatePreferences,
  } = useWorkspace();

  const [selectedSymbol, setSelectedSymbol] = useState<string>(initialSymbol);
  const [selectedExchange, setSelectedExchange] = useState<Exchange>(initialExchange);
  const [timeframe, setTimeframe] = useState<"5m" | "15m" | "1h" | "1d">(
    preferences.default_timeframe || "1d"
  );
  const [showEma20, setShowEma20] = useState(true);
  const [showEma50, setShowEma50] = useState(true);
  const [showVolume, setShowVolume] = useState(true);
  const [dragPanel, setDragPanel] = useState<string | null>(null);
  const [overPanel, setOverPanel] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<SymbolSearchItem[]>(CORE_WATCHLIST);
  const [searching, setSearching] = useState(false);

  const [quote, setQuote] = useState<QuoteSnapshot | null>(null);
  const [candles, setCandles] = useState<CandleSeriesResponse | null>(null);
  const [marketLoading, setMarketLoading] = useState(false);
  const [marketError, setMarketError] = useState<unknown>(null);

  const [strategies, setStrategies] = useState<StrategyRecord[]>([]);

  // Order Ticket State
  const [side, setSide] = useState<OrderSide>("BUY");
  const [segment, setSegment] = useState<Segment>("CNC");
  const [orderType, setOrderType] = useState<OrderType>("MARKET");
  const [quantity, setQuantity] = useState<string>("10");
  const [limitPrice, setLimitPrice] = useState<string>("");
  const [stopPrice, setStopPrice] = useState<string>("");
  const [plannedSl, setPlannedSl] = useState<string>("");
  const [plannedTarget, setPlannedTarget] = useState<string>("");
  const [maxFillPct, setMaxFillPct] = useState<string>("100");
  const [slippageBps, setSlippageBps] = useState<string>("5");

  // Risk Sizer
  const [riskPct, setRiskPct] = useState<string>("1.0");
  const [sizerNote, setSizerNote] = useState<string | null>(null);

  // Pre-Trade Journal Capture
  const [strategyId, setStrategyId] = useState<string>("");
  const [conviction, setConviction] = useState<number>(4);
  const [emotionalState, setEmotionalState] = useState<EmotionalState>("CALM");
  const [thesis, setThesis] = useState<string>("");
  const [mistakeTags, setMistakeTags] = useState<string[]>([]);

  // Idempotency & Preview
  const [idempotencyKey, setIdempotencyKey] = useState<string>("");
  const [preview, setPreview] = useState<OrderPreviewResponse | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);

  const [placingOrder, setPlacingOrder] = useState(false);
  const [orderError, setOrderError] = useState<unknown>(null);
  const [placedOrder, setPlacedOrder] = useState<OrderRecord | null>(null);

  useEffect(() => {
    setIdempotencyKey(generateIdempotencyKey());
  }, []);

  useEffect(() => {
    const paramSym = searchParams.get("symbol");
    const paramExch = searchParams.get("exchange");
    if (paramSym && paramSym.trim()) {
      setSelectedSymbol(paramSym.trim().toUpperCase());
    }
    if (paramExch === "BSE" || paramExch === "NSE") {
      setSelectedExchange(paramExch);
    }
  }, [searchParams]);

  useEffect(() => {
    setTimeframe(preferences.default_timeframe || "1d");
    setSlippageBps(String(toNum(preferences.default_slippage_bps, 5)));
  }, [preferences.default_timeframe, preferences.default_slippage_bps]);

  useEffect(() => {
    if (activePortfolio) {
      setRiskPct(String(toNum(activePortfolio.max_trade_risk_pct, 1)));
      if (activePortfolio.charge_profile === "NSE_MIS") setSegment("MIS");
      else if (activePortfolio.charge_profile === "RAW") setSegment("RAW");
      else setSegment("CNC");
    } else {
      if (preferences.default_charge_profile === "NSE_MIS") setSegment("MIS");
      else if (preferences.default_charge_profile === "RAW") setSegment("RAW");
      else setSegment("CNC");
    }
  }, [activePortfolio, preferences.default_charge_profile]);

  useEffect(() => {
    quantApi
      .listStrategies()
      .then(setStrategies)
      .catch(() => setStrategies([]));
  }, []);

  // Debounced NSE Catalog Search
  useEffect(() => {
    const q = searchQuery.trim();
    if (!q) {
      setSearchResults(CORE_WATCHLIST);
      return;
    }
    const timer = setTimeout(() => {
      setSearching(true);
      quantApi
        .searchSymbols(q)
        .then((items) => {
          setSearchResults(items);
        })
        .catch(() => {
          const filtered = CORE_WATCHLIST.filter(
            (i) =>
              i.symbol.includes(q.toUpperCase()) ||
              i.company_name.toLowerCase().includes(q.toLowerCase())
          );
          setSearchResults(filtered);
        })
        .finally(() => setSearching(false));
    }, 220);
    return () => clearTimeout(timer);
  }, [searchQuery]);

  const loadMarketData = useCallback(async () => {
    setMarketLoading(true);
    setMarketError(null);
    try {
      const barsCount = timeframe === "1d" ? 240 : 180;
      const [qData, cData] = await Promise.all([
        quantApi.getQuote(selectedSymbol, selectedExchange),
        quantApi.getCandles(selectedSymbol, timeframe, barsCount, selectedExchange),
      ]);
      setQuote(qData);
      setCandles(cData);

      const ltp = toNum(qData.last_price);
      if (ltp > 0) {
        setLimitPrice((prev) => prev || ltp.toFixed(2));
        setStopPrice((prev) => prev || ltp.toFixed(2));
      }
    } catch (err) {
      setMarketError(err);
    } finally {
      setMarketLoading(false);
    }
  }, [selectedSymbol, selectedExchange, timeframe]);

  useEffect(() => {
    setLimitPrice("");
    setStopPrice("");
    setPlannedSl("");
    setPlannedTarget("");
    setSizerNote(null);
    setPreview(null);
    setPlacedOrder(null);
    setIdempotencyKey(generateIdempotencyKey());
  }, [selectedSymbol, selectedExchange]);

  useEffect(() => {
    void loadMarketData();
  }, [loadMarketData]);

  // Live debounced charge preview
  const refreshPreview = useCallback(async () => {
    if (!activePortfolioId) return;
    const qtyNum = Number(quantity);
    if (!Number.isFinite(qtyNum) || qtyNum <= 0) {
      setPreview(null);
      return;
    }
    if (orderType === "LIMIT" && !(Number(limitPrice) > 0)) return;
    if (orderType === "STOP" && !(Number(stopPrice) > 0)) return;

    setPreviewLoading(true);
    setPreviewError(null);
    try {
      const res = await quantApi.previewOrder({
        portfolio_id: activePortfolioId,
        symbol: selectedSymbol,
        exchange: selectedExchange,
        segment,
        side,
        order_type: orderType,
        quantity: qtyNum,
        limit_price: orderType === "LIMIT" ? Number(limitPrice) : null,
        stop_price: orderType === "STOP" ? Number(stopPrice) : null,
        planned_sl: Number(plannedSl) > 0 ? Number(plannedSl) : null,
        planned_target: Number(plannedTarget) > 0 ? Number(plannedTarget) : null,
        slippage_bps: Number(slippageBps) >= 0 ? Number(slippageBps) : 5,
      });
      setPreview(res);
    } catch (err) {
      setPreviewError(err instanceof Error ? err.message : "Preview unavailable.");
    } finally {
      setPreviewLoading(false);
    }
  }, [
    activePortfolioId,
    selectedSymbol,
    selectedExchange,
    segment,
    side,
    orderType,
    quantity,
    limitPrice,
    stopPrice,
    plannedSl,
    plannedTarget,
    slippageBps,
  ]);

  useEffect(() => {
    const t = setTimeout(() => {
      void refreshPreview();
    }, 350);
    return () => clearTimeout(t);
  }, [refreshPreview]);

  const ltp = toNum(quote?.last_price);
  const entryPriceRef =
    orderType === "LIMIT" && Number(limitPrice) > 0
      ? Number(limitPrice)
      : orderType === "STOP" && Number(stopPrice) > 0
        ? Number(stopPrice)
        : ltp;

  const rr = useMemo(
    () =>
      calculateRiskReward(
        side,
        entryPriceRef,
        Number(plannedSl),
        Number(plannedTarget)
      ),
    [side, entryPriceRef, plannedSl, plannedTarget]
  );

  function handleApplyRiskSizer() {
    const eq = toNum(activePortfolio?.net_equity, 100000);
    const rPct = Number(riskPct);
    const sl = Number(plannedSl);
    if (!(sl > 0) || !(entryPriceRef > 0)) {
      setSizerNote("Enter a valid Planned Stop Loss price first.");
      return;
    }
    const res = calculateRiskPositionQty(eq, rPct, entryPriceRef, sl);
    if (res.qty <= 0) {
      setSizerNote(
        `SL distance (₹${res.riskPerShare}) exceeds budget (${formatINR(res.riskBudgetInr)}).`
      );
      return;
    }
    setQuantity(String(res.qty));
    setSizerNote(
      `Sized ${res.qty} shares · Max risk ${formatINR(res.riskBudgetInr)} (₹${res.riskPerShare}/sh)`
    );
  }

  function toggleMistakeTag(tag: string) {
    setMistakeTags((prev) =>
      prev.includes(tag) ? prev.filter((t) => t !== tag) : [...prev, tag]
    );
  }

  async function handleSubmitOrder(e: React.FormEvent) {
    e.preventDefault();
    setOrderError(null);
    setPlacedOrder(null);

    if (!activePortfolioId) {
      setOrderError("Select or create a virtual portfolio first.");
      return;
    }

    const validation = validateOrderInput({
      symbol: selectedSymbol,
      side,
      orderType,
      quantity: Number(quantity),
      limitPrice: orderType === "LIMIT" ? Number(limitPrice) : null,
      stopPrice: orderType === "STOP" ? Number(stopPrice) : null,
      plannedSl: Number(plannedSl) > 0 ? Number(plannedSl) : null,
      plannedTarget: Number(plannedTarget) > 0 ? Number(plannedTarget) : null,
      referencePrice: ltp,
      maxFillPct: Number(maxFillPct),
    });

    if (!validation.valid) {
      setOrderError(validation.errors.join(" "));
      return;
    }

    const activeKey = idempotencyKey || generateIdempotencyKey();
    setPlacingOrder(true);
    try {
      const order = await quantApi.placeOrder({
        portfolio_id: activePortfolioId,
        symbol: selectedSymbol,
        exchange: selectedExchange,
        segment,
        side,
        order_type: orderType,
        quantity: Number(quantity),
        limit_price: orderType === "LIMIT" ? Number(limitPrice) : null,
        stop_price: orderType === "STOP" ? Number(stopPrice) : null,
        planned_sl: Number(plannedSl) > 0 ? Number(plannedSl) : null,
        planned_target: Number(plannedTarget) > 0 ? Number(plannedTarget) : null,
        slippage_bps: Number(slippageBps) >= 0 ? Number(slippageBps) : 5,
        idempotency_key: activeKey,
        max_fill_pct: Number(maxFillPct) || 100,
        strategy_id: strategyId || null,
        thesis: thesis.trim(),
        conviction,
        emotional_state: emotionalState,
        mistake_tags: mistakeTags,
      });
      setPlacedOrder(order);
      // Generate a fresh key for the next independent trade
      setIdempotencyKey(generateIdempotencyKey());
      void refreshPortfolios();
      void refreshPreview();
    } catch (err) {
      setOrderError(err);
    } finally {
      setPlacingOrder(false);
    }
  }

  const latestInd = candles?.indicators?.[candles.indicators.length - 1];
  const dayLow = toNum(quote?.day_low);
  const dayHigh = toNum(quote?.day_high);
  const dayPctPos =
    dayHigh > dayLow ? Math.min(100, Math.max(0, ((ltp - dayLow) / (dayHigh - dayLow)) * 100)) : 50;
  const w52Low = toNum(quote?.week52_low);
  const w52High = toNum(quote?.week52_high);
  const w52PctPos =
    w52High > w52Low ? Math.min(100, Math.max(0, ((ltp - w52Low) / (w52High - w52Low)) * 100)) : 50;

  const isSymbolPinned = preferences.pinned_symbol_tabs.includes(selectedSymbol);

  function handlePanelDrop(targetPanelId: string) {
    if (dragPanel && dragPanel !== targetPanelId) {
      const next = reorderItems(
        preferences.desk_panel_order,
        dragPanel,
        targetPanelId
      );
      void updatePreferences({ desk_panel_order: next });
    }
    setDragPanel(null);
    setOverPanel(null);
  }

  function togglePinActiveSymbol() {
    if (isSymbolPinned) {
      void updatePreferences({
        pinned_symbol_tabs: preferences.pinned_symbol_tabs.filter(
          (s) => s !== selectedSymbol
        ),
      });
    } else {
      void updatePreferences({
        pinned_symbol_tabs: [...preferences.pinned_symbol_tabs, selectedSymbol].slice(
          0,
          10
        ),
      });
    }
  }

  return (
    <div className="grid grid-cols-1 gap-3 xl:grid-cols-12">
      {/* Watchlist & NSE Search (Draggable Pane) */}
      <section
        draggable
        onDragStart={(e) => {
          setDragPanel("watchlist");
          e.dataTransfer.effectAllowed = "move";
          e.dataTransfer.setData("text/plain", "watchlist");
        }}
        onDragOver={(e) => {
          e.preventDefault();
          if (dragPanel && dragPanel !== "watchlist") setOverPanel("watchlist");
        }}
        onDrop={(e) => {
          e.preventDefault();
          handlePanelDrop("watchlist");
        }}
        onDragEnd={() => {
          setDragPanel(null);
          setOverPanel(null);
        }}
        style={{
          order: Math.max(1, preferences.desk_panel_order.indexOf("watchlist") + 1),
        }}
        className={cn(
          "group panel flex flex-col p-3 xl:col-span-3 transition",
          overPanel === "watchlist" && "ring-2 ring-brand",
          dragPanel === "watchlist" && "opacity-60"
        )}
      >
        <div className="mb-2.5 flex items-center justify-between">
          <h2 className="flex items-center text-xs font-semibold uppercase tracking-wider text-ink-secondary">
            <span
              title="Drag panel to rearrange Trade Desk"
              className="w-0 overflow-hidden cursor-grab text-ink-muted opacity-0 transition-all group-hover:mr-1.5 group-hover:w-3.5 group-hover:opacity-80 active:cursor-grabbing"
            >
              <GripVertical className="h-3.5 w-3.5" />
            </span>
            NSE Marketwatch
          </h2>
          <span className="text-[10px] text-ink-muted">Click to load</span>
        </div>

        <div className="relative mb-2.5">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-ink-muted" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search NSE symbol (e.g. ZOMATO, SBIN)..."
            className="input-terminal w-full py-1.5 pl-8 pr-3 text-xs"
          />
        </div>

        {/* Allow direct custom symbol jump */}
        {searchQuery.trim().length >= 2 && (
          <button
            type="button"
            onClick={() => {
              setSelectedSymbol(searchQuery.trim().toUpperCase());
              setSelectedExchange("NSE");
            }}
            className="mb-2 rounded border border-brand/40 bg-brand/10 px-2.5 py-1.5 text-left text-[11px] font-medium text-brand hover:bg-brand/20"
          >
            Load ticker &ldquo;{searchQuery.trim().toUpperCase()}&rdquo; directly →
          </button>
        )}

        <div className="max-h-[540px] space-y-1 overflow-y-auto pr-1">
          {searching && (
            <div className="py-2 text-center text-[11px] text-ink-muted">
              Searching catalog...
            </div>
          )}
          {searchResults.map((item) => {
            const active = item.symbol === selectedSymbol;
            return (
              <button
                key={`${item.exchange}:${item.symbol}`}
                type="button"
                onClick={() => {
                  setSelectedSymbol(item.symbol);
                  setSelectedExchange(item.exchange);
                }}
                className={cn(
                  "flex w-full items-center justify-between rounded-md border px-2.5 py-2 text-left transition",
                  active
                    ? "border-brand/50 bg-brand/10"
                    : "border-transparent bg-elevated/40 hover:border-subtle hover:bg-elevated"
                )}
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span className="font-mono text-xs font-semibold text-ink-primary">
                      {item.symbol}
                    </span>
                    <span className="rounded bg-canvas px-1 text-[9px] text-ink-muted">
                      {item.exchange}
                    </span>
                  </div>
                  <div className="truncate text-[10px] text-ink-muted">
                    {item.company_name}
                  </div>
                </div>
                <span className="shrink-0 rounded bg-canvas px-1.5 py-0.5 text-[9px] text-ink-secondary">
                  {item.sector}
                </span>
              </button>
            );
          })}
        </div>
      </section>

      {/* Stock Telemetry Scorecard + Lightweight Chart (Draggable Pane) */}
      <section
        draggable
        onDragStart={(e) => {
          setDragPanel("chart");
          e.dataTransfer.effectAllowed = "move";
          e.dataTransfer.setData("text/plain", "chart");
        }}
        onDragOver={(e) => {
          e.preventDefault();
          if (dragPanel && dragPanel !== "chart") setOverPanel("chart");
        }}
        onDrop={(e) => {
          e.preventDefault();
          handlePanelDrop("chart");
        }}
        onDragEnd={() => {
          setDragPanel(null);
          setOverPanel(null);
        }}
        style={{
          order: Math.max(1, preferences.desk_panel_order.indexOf("chart") + 1),
        }}
        className={cn(
          "group space-y-3 xl:col-span-5 rounded-lg transition",
          overPanel === "chart" && "ring-2 ring-brand",
          dragPanel === "chart" && "opacity-60"
        )}
      >
        <ErrorBanner error={marketError} onRetry={loadMarketData} />

        {/* Telemetry Header */}
        <div className="panel p-3.5">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span
                  title="Drag panel to rearrange Trade Desk"
                  className="w-0 overflow-hidden cursor-grab text-ink-muted opacity-0 transition-all group-hover:w-3.5 group-hover:opacity-80 active:cursor-grabbing"
                >
                  <GripVertical className="h-3.5 w-3.5" />
                </span>
                <h1 className="font-mono text-lg font-bold text-ink-primary">
                  {selectedSymbol}
                </h1>
                <button
                  type="button"
                  onClick={togglePinActiveSymbol}
                  className={cn(
                    "inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-medium transition",
                    isSymbolPinned
                      ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300"
                      : "border-subtle bg-elevated text-ink-muted hover:border-brand/50 hover:text-brand"
                  )}
                  title="Pin/Unpin symbol as a draggable quick tab at top"
                >
                  <Pin className="h-2.5 w-2.5" />
                  {isSymbolPinned ? "Pinned Tab" : "Pin Tab"}
                </button>
                <span className="rounded border border-subtle bg-elevated px-1.5 py-0.5 text-[10px] font-medium text-ink-secondary">
                  {selectedExchange}
                </span>
                {quote?.sector && (
                  <span className="rounded bg-brand/10 px-2 py-0.5 text-[10px] font-medium text-brand">
                    {quote.sector}
                  </span>
                )}
                {quote && (
                  <FreshnessBadge tier={quote.freshness_tier} source={quote.source} />
                )}
              </div>
              <p className="mt-0.5 text-xs text-ink-secondary">
                {quote?.company_name ?? "Loading company metadata..."}
              </p>
            </div>

            <div className="text-right">
              <div className="num-mono text-xl font-bold text-ink-primary">
                {quote ? formatINR(quote.last_price) : "—"}
              </div>
              {quote && (
                <div
                  className={cn(
                    "num-mono text-xs font-semibold",
                    toNum(quote.change) >= 0 ? "text-emerald-400" : "text-rose-400"
                  )}
                >
                  {toNum(quote.change) >= 0 ? "+" : ""}
                  {toNum(quote.change).toFixed(2)} ({formatPct(quote.change_pct)})
                </div>
              )}
              <div className="mt-0.5 flex items-center justify-end gap-1.5 text-[10px] text-ink-muted">
                <span>IST: {formatDateTimeIST(quote?.quote_ts)}</span>
                <button
                  type="button"
                  onClick={() => void loadMarketData()}
                  disabled={marketLoading}
                  className="rounded p-0.5 hover:bg-elevated hover:text-ink-primary"
                  title="Refresh quote & candles"
                >
                  <RefreshCw className={cn("h-3 w-3", marketLoading && "animate-spin")} />
                </button>
              </div>
            </div>
          </div>

          {/* Range Meters + Key Intraday Stats */}
          {quote && (
            <div className="mt-3 grid grid-cols-1 gap-3 border-t border-subtle pt-3 sm:grid-cols-2">
              <div>
                <div className="flex justify-between text-[10px] text-ink-muted num-mono">
                  <span>Day L: {formatINR(dayLow)}</span>
                  <span>Day H: {formatINR(dayHigh)}</span>
                </div>
                <div className="relative mt-1 h-1.5 rounded-full bg-elevated">
                  <div
                    className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border border-canvas bg-brand"
                    style={{ left: `${dayPctPos}%` }}
                  />
                </div>
              </div>
              <div>
                <div className="flex justify-between text-[10px] text-ink-muted num-mono">
                  <span>52W L: {w52Low > 0 ? formatINR(w52Low) : "—"}</span>
                  <span>52W H: {w52High > 0 ? formatINR(w52High) : "—"}</span>
                </div>
                <div className="relative mt-1 h-1.5 rounded-full bg-elevated">
                  <div
                    className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border border-canvas bg-emerald-400"
                    style={{ left: `${w52PctPos}%` }}
                  />
                </div>
              </div>
            </div>
          )}

          {/* Latest Technical Indicators Strip */}
          {latestInd && (
            <div className="mt-2.5 flex flex-wrap items-center gap-2 border-t border-subtle pt-2.5 text-[11px] num-mono">
              <span className="rounded bg-elevated px-2 py-0.5 text-sky-400">
                EMA20: {latestInd.ema20 ? toNum(latestInd.ema20).toFixed(2) : "—"}
              </span>
              <span className="rounded bg-elevated px-2 py-0.5 text-amber-400">
                EMA50: {latestInd.ema50 ? toNum(latestInd.ema50).toFixed(2) : "—"}
              </span>
              <span className="inline-flex items-center rounded bg-elevated px-2 py-0.5 text-ink-primary">
                RSI(14): {latestInd.rsi14 ? toNum(latestInd.rsi14).toFixed(1) : "—"}
                <ExplainBadge topic="rsi" />
              </span>
              <span className="rounded bg-elevated px-2 py-0.5 text-ink-secondary">
                MACD: {latestInd.macd ? toNum(latestInd.macd).toFixed(2) : "—"}
              </span>
            </div>
          )}
        </div>

        {/* Chart Controls + TradingView Lightweight Chart */}
        <div className="panel p-3">
          <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
            <div className="inline-flex rounded border border-subtle bg-elevated p-0.5 text-[11px]">
              {(["5m", "15m", "1h", "1d"] as const).map((tf) => (
                <button
                  key={tf}
                  type="button"
                  onClick={() => setTimeframe(tf)}
                  className={cn(
                    "rounded px-2.5 py-0.5 font-mono font-medium transition",
                    timeframe === tf
                      ? "bg-brand text-slate-950"
                      : "text-ink-secondary hover:text-ink-primary"
                  )}
                >
                  {tf}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-1.5 text-[11px]">
              <button
                type="button"
                onClick={() => setShowEma20((v) => !v)}
                className={cn(
                  "rounded border px-2 py-0.5",
                  showEma20
                    ? "border-sky-500/40 bg-sky-500/15 text-sky-400"
                    : "border-subtle text-ink-muted"
                )}
              >
                EMA20
              </button>
              <button
                type="button"
                onClick={() => setShowEma50((v) => !v)}
                className={cn(
                  "rounded border px-2 py-0.5",
                  showEma50
                    ? "border-amber-500/40 bg-amber-500/15 text-amber-400"
                    : "border-subtle text-ink-muted"
                )}
              >
                EMA50
              </button>
              <button
                type="button"
                onClick={() => setShowVolume((v) => !v)}
                className={cn(
                  "rounded border px-2 py-0.5",
                  showVolume
                    ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-400"
                    : "border-subtle text-ink-muted"
                )}
              >
                Vol
              </button>
            </div>
          </div>

          {candles && candles.bars.length > 0 ? (
            <PriceChart
              bars={candles.bars}
              indicators={candles.indicators}
              showEma20={showEma20}
              showEma50={showEma50}
              showVolume={showVolume}
              height={405}
            />
          ) : (
            <div className="flex h-[405px] items-center justify-center rounded-lg border border-dashed border-subtle text-xs text-ink-muted">
              {marketLoading
                ? `Loading ${selectedSymbol} ${timeframe} market candles...`
                : "No candle bars available for this symbol/timeframe."}
            </div>
          )}
        </div>
      </section>

      {/* Institutional Order Ticket + Journal Thesis Capture (Draggable Pane) */}
      <section
        draggable
        onDragStart={(e) => {
          setDragPanel("order_ticket");
          e.dataTransfer.effectAllowed = "move";
          e.dataTransfer.setData("text/plain", "order_ticket");
        }}
        onDragOver={(e) => {
          e.preventDefault();
          if (dragPanel && dragPanel !== "order_ticket") setOverPanel("order_ticket");
        }}
        onDrop={(e) => {
          e.preventDefault();
          handlePanelDrop("order_ticket");
        }}
        onDragEnd={() => {
          setDragPanel(null);
          setOverPanel(null);
        }}
        style={{
          order: Math.max(1, preferences.desk_panel_order.indexOf("order_ticket") + 1),
        }}
        className={cn(
          "group panel p-3.5 xl:col-span-4 transition",
          overPanel === "order_ticket" && "ring-2 ring-brand",
          dragPanel === "order_ticket" && "opacity-60"
        )}
      >
        <form onSubmit={handleSubmitOrder} className="space-y-3 text-xs">
          <div className="flex items-center justify-between border-b border-subtle pb-2">
            <div>
              <h2 className="flex items-center text-xs font-bold uppercase tracking-wider text-ink-primary">
                <span
                  title="Drag panel to rearrange Trade Desk"
                  className="w-0 overflow-hidden cursor-grab text-ink-muted opacity-0 transition-all group-hover:mr-1.5 group-hover:w-3.5 group-hover:opacity-80 active:cursor-grabbing"
                >
                  <GripVertical className="h-3.5 w-3.5" />
                </span>
                Order Ticket · {selectedSymbol}
              </h2>
              <p className="text-[10px] text-ink-muted">
                Cash: {formatINR(activePortfolio?.cash_balance)}
              </p>
            </div>
            <span className="inline-flex items-center gap-1 rounded bg-elevated px-2 py-0.5 font-mono text-[10px] text-ink-muted">
              <ShieldCheck className="h-3 w-3 text-emerald-400" />
              Idempotent
              <ExplainBadge topic="idempotency" />
            </span>
          </div>

          {/* BUY / SELL */}
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => setSide("BUY")}
              className={cn(
                "rounded-md border py-2 font-bold tracking-wide transition",
                side === "BUY"
                  ? "border-emerald-500 bg-emerald-500 text-slate-950"
                  : "border-subtle bg-elevated text-ink-secondary hover:text-ink-primary"
              )}
            >
              BUY
            </button>
            <button
              type="button"
              onClick={() => setSide("SELL")}
              className={cn(
                "rounded-md border py-2 font-bold tracking-wide transition",
                side === "SELL"
                  ? "border-rose-500 bg-rose-500 text-white"
                  : "border-subtle bg-elevated text-ink-secondary hover:text-ink-primary"
              )}
            >
              SELL
            </button>
          </div>

          {/* Segment & Order Type */}
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="mb-1 flex items-center text-[11px] font-medium text-ink-secondary">
                Segment <ExplainBadge topic="cnc_mis" />
              </label>
              <select
                value={segment}
                onChange={(e) => setSegment(e.target.value as Segment)}
                className="input-terminal w-full px-2.5 py-1.5"
              >
                <option value="CNC">CNC (Delivery)</option>
                <option value="MIS">MIS (Intraday)</option>
                <option value="RAW">RAW (Zero Fee)</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-medium text-ink-secondary">
                Order Type
              </label>
              <select
                value={orderType}
                onChange={(e) => setOrderType(e.target.value as OrderType)}
                className="input-terminal w-full px-2.5 py-1.5"
              >
                <option value="MARKET">MARKET</option>
                <option value="LIMIT">LIMIT</option>
                <option value="STOP">STOP (SL-M)</option>
              </select>
            </div>
          </div>

          {/* Price Inputs when LIMIT or STOP */}
          {orderType === "LIMIT" && (
            <div>
              <label className="mb-1 block text-[11px] font-medium text-ink-secondary">
                Limit Price (₹)
              </label>
              <input
                type="number"
                step="0.05"
                min="0.05"
                value={limitPrice}
                onChange={(e) => setLimitPrice(e.target.value)}
                className="input-terminal num-mono w-full px-2.5 py-1.5"
                required
              />
            </div>
          )}

          {orderType === "STOP" && (
            <div>
              <label className="mb-1 block text-[11px] font-medium text-ink-secondary">
                Stop Trigger Price (₹)
              </label>
              <input
                type="number"
                step="0.05"
                min="0.05"
                value={stopPrice}
                onChange={(e) => setStopPrice(e.target.value)}
                className="input-terminal num-mono w-full px-2.5 py-1.5"
                required
              />
            </div>
          )}

          {/* Quantity + Risk-Based Position Sizer */}
          <div className="rounded-lg border border-subtle bg-elevated/60 p-2.5 space-y-2">
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block text-[11px] font-medium text-ink-secondary">
                  Quantity (Shares)
                </label>
                <input
                  type="number"
                  min="1"
                  step="1"
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  className="input-terminal num-mono w-full px-2.5 py-1.5 font-semibold"
                  required
                />
              </div>
              <div>
                <label className="mb-1 flex items-center text-[11px] font-medium text-ink-secondary">
                  Risk Budget % <ExplainBadge topic="risk_sizing" />
                </label>
                <div className="flex gap-1">
                  <input
                    type="number"
                    step="0.25"
                    min="0.1"
                    max="25"
                    value={riskPct}
                    onChange={(e) => setRiskPct(e.target.value)}
                    className="input-terminal num-mono w-full px-2 py-1.5"
                  />
                  <button
                    type="button"
                    onClick={handleApplyRiskSizer}
                    title="Auto-size shares from Planned Stop Loss"
                    className="inline-flex shrink-0 items-center gap-1 rounded border border-brand/40 bg-brand/15 px-2 py-1 text-[10px] font-semibold text-brand hover:bg-brand/25"
                  >
                    <Calculator className="h-3 w-3" />
                    Size
                  </button>
                </div>
              </div>
            </div>
            {sizerNote && (
              <div className="text-[10px] text-brand num-mono">{sizerNote}</div>
            )}

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block text-[10px] text-ink-muted">
                  Planned Stop Loss (₹)
                </label>
                <input
                  type="number"
                  step="0.05"
                  value={plannedSl}
                  onChange={(e) => setPlannedSl(e.target.value)}
                  placeholder="Optional SL"
                  className="input-terminal num-mono w-full px-2 py-1"
                />
              </div>
              <div>
                <label className="mb-1 block text-[10px] text-ink-muted">
                  Planned Target (₹)
                </label>
                <input
                  type="number"
                  step="0.05"
                  value={plannedTarget}
                  onChange={(e) => setPlannedTarget(e.target.value)}
                  placeholder="Optional Target"
                  className="input-terminal num-mono w-full px-2 py-1"
                />
              </div>
            </div>

            {plannedSl && plannedTarget && (
              <div className="flex items-center justify-between rounded bg-canvas px-2 py-1 text-[11px] num-mono">
                <span className="text-ink-muted">Planned Risk : Reward</span>
                <span
                  className={cn(
                    "font-bold",
                    !rr.isValid
                      ? "text-rose-400"
                      : rr.ratio >= 2
                        ? "text-emerald-400"
                        : "text-amber-400"
                  )}
                >
                  {rr.isValid ? `1 : ${rr.ratio.toFixed(2)}` : "Invalid SL/Target"}
                </span>
              </div>
            )}
          </div>

          {/* Simulation Controls: Partial Fill % & Slippage */}
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="mb-1 flex items-center text-[10px] text-ink-muted">
                Max Fill % Sim <ExplainBadge topic="partial_fill" />
              </label>
              <input
                type="number"
                min="1"
                max="100"
                step="5"
                value={maxFillPct}
                onChange={(e) => setMaxFillPct(e.target.value)}
                className="input-terminal num-mono w-full px-2 py-1"
              />
            </div>
            <div>
              <label className="mb-1 flex items-center text-[10px] text-ink-muted">
                Slippage (bps) <ExplainBadge topic="slippage" />
              </label>
              <input
                type="number"
                min="0"
                max="200"
                step="1"
                value={slippageBps}
                onChange={(e) => setSlippageBps(e.target.value)}
                className="input-terminal num-mono w-full px-2 py-1"
              />
            </div>
          </div>

          {/* Live Charge Preview */}
          <div className="rounded-lg border border-subtle bg-elevated/40 p-2.5 text-[11px]">
            <div className="mb-1.5 flex items-center justify-between font-semibold text-ink-secondary">
              <span className="flex items-center">
                NSE Charge Breakdown <ExplainBadge topic="stt" />
              </span>
              {previewLoading && (
                <span className="text-[10px] text-brand">Calculating...</span>
              )}
            </div>
            {preview ? (
              <div className="space-y-1 num-mono">
                <div className="flex justify-between">
                  <span className="text-ink-muted">Est. Fill × Qty</span>
                  <span>
                    {formatINR(preview.estimated_fill_price)} × {quantity} ={" "}
                    {formatINR(preview.gross_value)}
                  </span>
                </div>
                <div className="flex justify-between text-[10px] text-ink-muted">
                  <span>Brokerage + STT + Stamp + GST</span>
                  <span>
                    {formatINR(preview.charges.brokerage)} +{" "}
                    {formatINR(preview.charges.stt)} +{" "}
                    {formatINR(preview.charges.stamp_duty)} +{" "}
                    {formatINR(preview.charges.gst)}
                  </span>
                </div>
                <div className="flex justify-between text-[10px] text-ink-muted">
                  <span>Exch + SEBI + Slippage</span>
                  <span>
                    {formatINR(
                      toNum(preview.charges.exchange_fee) +
                        toNum(preview.charges.sebi_fee)
                    )}{" "}
                    + {formatINR(preview.charges.slippage_cost)}
                  </span>
                </div>
                <div className="flex justify-between border-t border-subtle pt-1 font-semibold">
                  <span>Total Statutory & Slippage</span>
                  <span className="text-amber-400">
                    {formatINR(preview.charges.total)}
                  </span>
                </div>
                <div className="flex justify-between font-bold text-ink-primary">
                  <span>Net Cash Impact</span>
                  <span>{formatINR(preview.net_cash_impact)}</span>
                </div>
                {preview.warnings.length > 0 && (
                  <div className="mt-1.5 rounded border border-amber-500/40 bg-amber-500/10 p-1.5 text-[10px] text-amber-300 font-sans">
                    {preview.warnings.join(" • ")}
                  </div>
                )}
              </div>
            ) : (
              <div className="text-[10px] text-ink-muted">
                {previewError || "Enter valid quantity to preview live statutory charges."}
              </div>
            )}
          </div>

          {/* Pre-Trade Journal Capture */}
          <div className="space-y-2 rounded-lg border border-subtle bg-elevated/40 p-2.5">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-semibold text-ink-secondary">
                Pre-Trade Thesis & Psychology
              </span>
              <div className="flex items-center gap-0.5">
                {[1, 2, 3, 4, 5].map((star) => (
                  <button
                    key={star}
                    type="button"
                    onClick={() => setConviction(star)}
                    aria-label={`Conviction ${star}`}
                    className="p-0.5"
                  >
                    <Star
                      className={cn(
                        "h-3.5 w-3.5",
                        star <= conviction
                          ? "fill-amber-400 text-amber-400"
                          : "text-ink-muted"
                      )}
                    />
                  </button>
                ))}
              </div>
            </div>

            <select
              value={strategyId}
              onChange={(e) => setStrategyId(e.target.value)}
              className="input-terminal w-full px-2.5 py-1.5 text-[11px]"
            >
              <option value="">No Strategy Playbook Selected</option>
              {strategies.map((st) => (
                <option key={st.id} value={st.id}>
                  {st.name} ({st.category} · {toNum(st.target_rr)}R)
                </option>
              ))}
            </select>

            <div className="flex flex-wrap gap-1">
              {EMOTIONS.map((emo) => (
                <button
                  key={emo}
                  type="button"
                  onClick={() => setEmotionalState(emo)}
                  className={cn(
                    "rounded border px-2 py-0.5 text-[10px] font-medium transition",
                    emotionalState === emo
                      ? "border-brand bg-brand/20 text-brand"
                      : "border-subtle bg-canvas text-ink-muted hover:text-ink-primary"
                  )}
                >
                  {emo}
                </button>
              ))}
            </div>

            <textarea
              rows={2}
              value={thesis}
              onChange={(e) => setThesis(e.target.value)}
              placeholder="Why are you taking this setup? Entry trigger, invalidation, catalysts..."
              className="input-terminal w-full px-2.5 py-1.5 text-[11px]"
            />

            <div className="flex flex-wrap gap-1">
              {PRE_MISTAKE_FLAGS.map((flag) => {
                const active = mistakeTags.includes(flag);
                return (
                  <button
                    key={flag}
                    type="button"
                    onClick={() => toggleMistakeTag(flag)}
                    className={cn(
                      "rounded border px-1.5 py-0.5 text-[10px]",
                      active
                        ? "border-rose-500/50 bg-rose-500/15 text-rose-300"
                        : "border-subtle bg-canvas text-ink-muted"
                    )}
                  >
                    {flag}
                  </button>
                );
              })}
            </div>
          </div>

          <ErrorBanner error={orderError} />

          {placedOrder && (
            <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 p-2.5 text-xs">
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5 font-semibold text-emerald-300">
                  <CheckCircle2 className="h-4 w-4" />
                  Order Accepted ({placedOrder.symbol})
                </span>
                <OrderStatusBadge status={placedOrder.status} />
              </div>
              <div className="mt-1 num-mono text-[11px] text-ink-secondary">
                Filled {toNum(placedOrder.filled_quantity)} /{" "}
                {toNum(placedOrder.quantity)} · Key #{placedOrder.idempotency_key.slice(0, 8)}
              </div>
            </div>
          )}

          <button
            type="submit"
            disabled={placingOrder || !activePortfolioId}
            className={cn(
              "w-full rounded-md py-2.5 text-xs font-bold tracking-wide transition disabled:opacity-50",
              side === "BUY"
                ? "bg-emerald-500 text-slate-950 hover:bg-emerald-400"
                : "bg-rose-500 text-white hover:bg-rose-400"
            )}
          >
            {placingOrder
              ? "Submitting Virtual Order..."
              : `${side} ${quantity || 0} ${selectedSymbol} (${segment} · ${orderType})`}
          </button>

          <div className="flex items-center justify-between text-[10px] text-ink-muted">
            <span className="font-mono">
              Key: {idempotencyKey ? idempotencyKey.slice(0, 12) : "..."}
            </span>
            <span>Virtual ₹0 Execution</span>
          </div>
        </form>
      </section>
    </div>
  );
}

export default function DeskPage() {
  return (
    <Suspense
      fallback={
        <div className="panel p-8 text-center text-xs text-ink-muted">
          Initializing Paper Trade Desk...
        </div>
      }
    >
      <TradeDeskInner />
    </Suspense>
  );
}
