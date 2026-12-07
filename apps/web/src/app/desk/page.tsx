"use client";

import React, { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  Activity,
  BookmarkPlus,
  Calculator,
  CandlestickChart,
  CheckCircle2,
  Clock,
  GripVertical,
  LineChart,
  Minus,
  Pin,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  TrendingUp,
  X,
} from "lucide-react";
import { ErrorBanner } from "@/components/ErrorBanner";
import { ExplainBadge } from "@/components/ExplainBadge";
import { FreshnessBadge, OrderStatusBadge } from "@/components/FreshnessBadge";
import {
  PriceChart,
  type HorizontalPriceLine,
} from "@/components/LightweightChart";
import { useWorkspace } from "@/context/WorkspaceContext";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import {
  calculateRiskPositionQty,
  calculateRiskReward,
  formatDateTimeIST,
  formatHoldingDuration,
  formatINR,
  formatPct,
  formatSignedINR,
  generateIdempotencyKey,
  toNum,
  validateOrderInput,
} from "@/lib/format";
import { reorderItems } from "@/lib/workspacePrefs";
import type {
  CandleSeriesResponse,
  ChartTimeframe,
  EmotionalState,
  Exchange,
  OrderPreviewResponse,
  OrderRecord,
  OrderSide,
  OrderType,
  PositionView,
  QuoteSnapshot,
  Segment,
  StrategyRecord,
  SymbolSearchItem,
  TradeHistoryItem,
  WatchlistRecord,
} from "@/types/api";

const CORE_WATCHLIST: SymbolSearchItem[] = [
  { symbol: "RELIANCE", exchange: "NSE", company_name: "Reliance Industries Ltd.", sector: "Energy", index_universe: "NIFTY 50" },
  { symbol: "TCS", exchange: "NSE", company_name: "Tata Consultancy Services Ltd.", sector: "IT", index_universe: "NIFTY 50" },
  { symbol: "HDFCBANK", exchange: "NSE", company_name: "HDFC Bank Ltd.", sector: "Banking", index_universe: "NIFTY 50" },
  { symbol: "INFY", exchange: "NSE", company_name: "Infosys Ltd.", sector: "IT", index_universe: "NIFTY 50" },
  { symbol: "ICICIBANK", exchange: "NSE", company_name: "ICICI Bank Ltd.", sector: "Banking", index_universe: "NIFTY 50" },
  { symbol: "SBIN", exchange: "NSE", company_name: "State Bank of India", sector: "Banking", index_universe: "NIFTY 50" },
  { symbol: "TATAMOTORS", exchange: "NSE", company_name: "Tata Motors Ltd.", sector: "Auto", index_universe: "NIFTY 50" },
  { symbol: "ITC", exchange: "NSE", company_name: "ITC Ltd.", sector: "FMCG", index_universe: "NIFTY 50" },
  { symbol: "BHARTIARTL", exchange: "NSE", company_name: "Bharti Airtel Ltd.", sector: "Telecom", index_universe: "NIFTY 50" },
  { symbol: "LT", exchange: "NSE", company_name: "Larsen & Toubro Ltd.", sector: "Infrastructure", index_universe: "NIFTY 50" },
  { symbol: "^NSEI", exchange: "NSE", company_name: "NIFTY 50 Benchmark Index", sector: "Index", index_universe: "Index" },
];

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

const HOLDING_HORIZONS = [2, 3, 6, 9, 12, 15] as const;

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

const HLINE_STORAGE_KEY = "vtl_chart_hlines_v1";

function TradeDeskInner() {
  const searchParams = useSearchParams();
  const initialSymbol = (searchParams.get("symbol") || "RELIANCE").toUpperCase();
  const initialExchange: Exchange =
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
  const [activeRange, setActiveRange] = useState<RangePresetId | null>("1Y");
  const [timeframe, setTimeframe] = useState<ChartTimeframe>(
    preferences.default_timeframe || "1d"
  );
  const [barsCount, setBarsCount] = useState<number>(260);
  const [chartType, setChartType] = useState<"candlestick" | "line" | "area">(
    "candlestick"
  );

  // Overlays & Sub-panes
  const [showEma20, setShowEma20] = useState(true);
  const [showEma50, setShowEma50] = useState(true);
  const [showEma100, setShowEma100] = useState(false);
  const [showEma200, setShowEma200] = useState(false);
  const [showSma20, setShowSma20] = useState(false);
  const [showSma50, setShowSma50] = useState(false);
  const [showSma200, setShowSma200] = useState(false);
  const [showBollinger, setShowBollinger] = useState(false);
  const [showVolume, setShowVolume] = useState(true);
  const [showRsi, setShowRsi] = useState(false);
  const [showMacd, setShowMacd] = useState(false);

  // Drawing H-lines
  const [drawingLineMode, setDrawingLineMode] = useState(false);
  const [allHLines, setAllHLines] = useState<Record<string, HorizontalPriceLine[]>>({});

  // Draggable Desk Panels
  const [dragPanel, setDragPanel] = useState<string | null>(null);
  const [overPanel, setOverPanel] = useState<string | null>(null);

  // Screener / Symbol rail
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] =
    useState<SymbolSearchItem[]>(CORE_WATCHLIST);
  const [searching, setSearching] = useState(false);

  // Market data & portfolio context for active stock
  const [quote, setQuote] = useState<QuoteSnapshot | null>(null);
  const [candles, setCandles] = useState<CandleSeriesResponse | null>(null);
  const [marketLoading, setMarketLoading] = useState(false);
  const [marketError, setMarketError] = useState<unknown>(null);

  const [symbolTrades, setSymbolTrades] = useState<TradeHistoryItem[]>([]);
  const [selectedTradeMarker, setSelectedTradeMarker] =
    useState<TradeHistoryItem | null>(null);
  const [openPositions, setOpenPositions] = useState<PositionView[]>([]);
  const [openOrders, setOpenOrders] = useState<OrderRecord[]>([]);
  const [strategies, setStrategies] = useState<StrategyRecord[]>([]);
  const [watchlists, setWatchlists] = useState<WatchlistRecord[]>([]);
  const [watchlistSavedMsg, setWatchlistSavedMsg] = useState<string | null>(null);

  // Order Ticket State
  const [side, setSide] = useState<OrderSide>("BUY");
  const [segment, setSegment] = useState<Segment>("CNC");
  const [orderType, setOrderType] = useState<OrderType>(
    preferences.default_order_type || "MARKET"
  );
  const [quantity, setQuantity] = useState<string>("10");
  const [limitPrice, setLimitPrice] = useState<string>("");
  const [stopPrice, setStopPrice] = useState<string>("");
  const [plannedSl, setPlannedSl] = useState<string>("");
  const [plannedTarget, setPlannedTarget] = useState<string>("");
  const [maxFillPct, setMaxFillPct] = useState<string>("100");
  const [slippageBps, setSlippageBps] = useState<string>("5");
  const [mobileOrderDrawerOpen, setMobileOrderDrawerOpen] = useState(false);

  // Positional holding & structured thesis state
  const [intendedMonths, setIntendedMonths] = useState<number | null>(6);
  const [customMonths, setCustomMonths] = useState<string>("");
  const [riskPct, setRiskPct] = useState<string>("1.0");
  const [sizerNote, setSizerNote] = useState<string | null>(null);
  const [strategyId, setStrategyId] = useState<string>("");
  const [conviction, setConviction] = useState<number>(4);
  const [emotionalState, setEmotionalState] = useState<EmotionalState>("CALM");
  const [thesis, setThesis] = useState<string>("");
  const [entryReason, setEntryReason] = useState<string>("");
  const [riskFactors, setRiskFactors] = useState<string>("");
  const [marketConditions, setMarketConditions] = useState<string>("");
  const [mistakeTags, setMistakeTags] = useState<string[]>([]);

  const [idempotencyKey, setIdempotencyKey] = useState<string>("");
  const [preview, setPreview] = useState<OrderPreviewResponse | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);

  const [placingOrder, setPlacingOrder] = useState(false);
  const [orderError, setOrderError] = useState<unknown>(null);
  const [placedOrder, setPlacedOrder] = useState<OrderRecord | null>(null);

  // Load persisted chart horizontal lines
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
    () => allHLines[selectedSymbol] ?? [],
    [allHLines, selectedSymbol]
  );

  function handleAddHorizontalLine(price: number) {
    const newLine: HorizontalPriceLine = {
      id: `${Date.now()}`,
      price,
      label: `S/R ₹${price.toFixed(0)}`,
      color: "#f59e0b",
    };
    const next = {
      ...allHLines,
      [selectedSymbol]: [...symbolHLines, newLine].slice(-12),
    };
    persistHLines(next);
    setDrawingLineMode(false);
  }

  function handleClearHLines() {
    const next = { ...allHLines };
    delete next[selectedSymbol];
    persistHLines(next);
  }

  useEffect(() => {
    setIdempotencyKey(generateIdempotencyKey());
  }, []);

  useEffect(() => {
    const paramSym = searchParams.get("symbol");
    const paramExch = searchParams.get("exchange");
    const paramSide = searchParams.get("side");
    if (paramSym && paramSym.trim()) {
      setSelectedSymbol(paramSym.trim().toUpperCase());
    }
    if (paramExch === "BSE" || paramExch === "NSE") {
      setSelectedExchange(paramExch);
    }
    if (paramSide === "BUY" || paramSide === "SELL") {
      setSide(paramSide);
    }
  }, [searchParams]);

  useEffect(() => {
    setTimeframe(preferences.default_timeframe || "1d");
    setSlippageBps(String(toNum(preferences.default_slippage_bps, 5)));
    if (preferences.default_order_type) {
      setOrderType(preferences.default_order_type);
    }
  }, [
    preferences.default_timeframe,
    preferences.default_slippage_bps,
    preferences.default_order_type,
  ]);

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
    quantApi.listStrategies().then(setStrategies).catch(() => setStrategies([]));
    quantApi.listWatchlists(false).then(setWatchlists).catch(() => setWatchlists([]));
  }, []);

  // Load current holdings, resting orders, and symbol execution markers
  const loadPortfolioSymbolContext = useCallback(async () => {
    if (!activePortfolioId) return;
    try {
      const [ws, hist] = await Promise.all([
        quantApi.getPortfolioSummary(activePortfolioId),
        quantApi.getSymbolTradeHistory(selectedSymbol, activePortfolioId),
      ]);
      setOpenPositions(ws.positions);
      setOpenOrders(
        ws.orders.filter(
          (o) => o.status === "OPEN" || o.status === "PARTIAL"
        )
      );
      setSymbolTrades(hist.trades);
    } catch {
      /* non-fatal auxiliary context */
    }
  }, [activePortfolioId, selectedSymbol]);

  useEffect(() => {
    void loadPortfolioSymbolContext();
  }, [loadPortfolioSymbolContext]);

  // Debounced NSE/BSE Catalog Search
  useEffect(() => {
    const q = searchQuery.trim();
    if (!q) {
      setSearchResults(CORE_WATCHLIST);
      return;
    }
    const timer = setTimeout(() => {
      setSearching(true);
      quantApi
        .searchSymbols(q, "NSE", 30, false)
        .then(setSearchResults)
        .catch(() => {
          const upper = q.toUpperCase();
          setSearchResults(
            CORE_WATCHLIST.filter(
              (i) =>
                i.symbol.includes(upper) ||
                i.company_name.toUpperCase().includes(upper)
            )
          );
        })
        .finally(() => setSearching(false));
    }, 180);
    return () => clearTimeout(timer);
  }, [searchQuery]);

  const loadMarketData = useCallback(async () => {
    setMarketLoading(true);
    setMarketError(null);
    try {
      const [qData, cData] = await Promise.all([
        quantApi.getQuote(selectedSymbol, selectedExchange),
        quantApi.getCandles(selectedSymbol, timeframe, barsCount, selectedExchange),
      ]);
      setQuote(qData);
      setCandles(cData);

      const ltpVal = toNum(qData.last_price);
      if (ltpVal > 0) {
        setLimitPrice((prev) => prev || ltpVal.toFixed(2));
        setStopPrice((prev) => prev || ltpVal.toFixed(2));
      }
    } catch (err) {
      setMarketError(err);
    } finally {
      setMarketLoading(false);
    }
  }, [selectedSymbol, selectedExchange, timeframe, barsCount]);

  useEffect(() => {
    setLimitPrice("");
    setStopPrice("");
    setPlannedSl("");
    setPlannedTarget("");
    setSizerNote(null);
    setPreview(null);
    setPlacedOrder(null);
    setSelectedTradeMarker(null);
    setWatchlistSavedMsg(null);
    setIdempotencyKey(generateIdempotencyKey());
  }, [selectedSymbol, selectedExchange]);

  useEffect(() => {
    void loadMarketData();
  }, [loadMarketData]);

  // Optional auto-refresh based on saved user interval preference
  useEffect(() => {
    const sec = preferences.data_refresh_seconds ?? 30;
    if (sec <= 0) return;
    const id = window.setInterval(() => {
      void loadMarketData();
    }, sec * 1000);
    return () => window.clearInterval(id);
  }, [preferences.data_refresh_seconds, loadMarketData]);

  const activeHolding = useMemo(
    () =>
      openPositions.find(
        (p) => p.symbol === selectedSymbol && p.segment === segment
      ) ?? openPositions.find((p) => p.symbol === selectedSymbol) ?? null,
    [openPositions, selectedSymbol, segment]
  );

  // Live debounced charge preview
  const refreshPreview = useCallback(async () => {
    if (!activePortfolioId) return;
    const qtyNum = Number(quantity);
    if (!Number.isFinite(qtyNum) || qtyNum <= 0) {
      setPreview(null);
      return;
    }
    if ((orderType === "LIMIT" || orderType === "STOP_LIMIT") && !(Number(limitPrice) > 0)) return;
    if ((orderType === "STOP" || orderType === "STOP_LIMIT") && !(Number(stopPrice) > 0)) return;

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
        limit_price:
          orderType === "LIMIT" || orderType === "STOP_LIMIT"
            ? Number(limitPrice)
            : null,
        stop_price:
          orderType === "STOP" || orderType === "STOP_LIMIT"
            ? Number(stopPrice)
            : null,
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
    }, 320);
    return () => clearTimeout(t);
  }, [refreshPreview]);

  const ltp = toNum(quote?.last_price);
  const entryPriceRef =
    (orderType === "LIMIT" || orderType === "STOP_LIMIT") && Number(limitPrice) > 0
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

  // Estimated realized net P&L for SELL preview
  const estimatedSellPnl = useMemo(() => {
    if (side !== "SELL" || !activeHolding) return null;
    const qtyNum = Number(quantity);
    if (!Number.isFinite(qtyNum) || qtyNum <= 0) return null;
    const avgCost = toNum(activeHolding.avg_entry_price);
    const estPx = toNum(preview?.estimated_fill_price, entryPriceRef);
    const estCharges = toNum(preview?.charges.total, 0);
    const gross = (estPx - avgCost) * qtyNum;
    return gross - estCharges;
  }, [side, activeHolding, quantity, preview, entryPriceRef]);

  function handleSelectPreset(preset: {
    id: RangePresetId;
    timeframe: ChartTimeframe;
    bars: number;
  }) {
    setActiveRange(preset.id);
    setTimeframe(preset.timeframe);
    setBarsCount(preset.bars);
  }

  function handleSelectManualTimeframe(tf: ChartTimeframe) {
    setActiveRange(null);
    setTimeframe(tf);
    setBarsCount(tf === "1d" ? 260 : tf === "1wk" || tf === "1mo" ? 240 : 180);
  }

  function openChartAction(targetSide: OrderSide) {
    setSide(targetSide);
    if (targetSide === "SELL" && activeHolding) {
      setQuantity(String(toNum(activeHolding.quantity)));
    }
    setMobileOrderDrawerOpen(true);
    if (typeof window !== "undefined" && window.innerWidth >= 1280) {
      document.getElementById("order-ticket-panel")?.scrollIntoView({
        behavior: "smooth",
        block: "nearest",
      });
    }
  }

  async function handleQuickAddToWatchlist() {
    setWatchlistSavedMsg(null);
    try {
      let targetWlId = watchlists[0]?.id;
      if (!targetWlId) {
        const created = await quantApi.createWatchlist({ name: "Core Positional" });
        targetWlId = created.id;
        setWatchlists([created]);
      }
      await quantApi.addWatchlistItem(targetWlId, {
        symbol: selectedSymbol,
        exchange: selectedExchange,
      });
      setWatchlistSavedMsg(`Added ${selectedSymbol} to watchlist`);
      setTimeout(() => setWatchlistSavedMsg(null), 3000);
    } catch {
      setWatchlistSavedMsg("Could not add to watchlist");
    }
  }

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

    const limNum =
      orderType === "LIMIT" || orderType === "STOP_LIMIT"
        ? Number(limitPrice)
        : null;
    const stpNum =
      orderType === "STOP" || orderType === "STOP_LIMIT"
        ? Number(stopPrice)
        : null;

    const validation = validateOrderInput({
      symbol: selectedSymbol,
      side,
      orderType,
      quantity: Number(quantity),
      limitPrice: limNum,
      stopPrice: stpNum,
      plannedSl: Number(plannedSl) > 0 ? Number(plannedSl) : null,
      plannedTarget: Number(plannedTarget) > 0 ? Number(plannedTarget) : null,
      referencePrice: ltp,
      maxFillPct: Number(maxFillPct),
    });

    if (!validation.valid) {
      setOrderError(validation.errors.join(" "));
      return;
    }

    const effMonths =
      customMonths.trim() && Number(customMonths) >= 1
        ? Math.min(120, Math.round(Number(customMonths)))
        : intendedMonths;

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
        limit_price: limNum,
        stop_price: stpNum,
        planned_sl: Number(plannedSl) > 0 ? Number(plannedSl) : null,
        planned_target: Number(plannedTarget) > 0 ? Number(plannedTarget) : null,
        slippage_bps: Number(slippageBps) >= 0 ? Number(slippageBps) : 5,
        idempotency_key: activeKey,
        max_fill_pct: Number(maxFillPct) || 100,
        strategy_id: strategyId || null,
        intended_holding_months: side === "BUY" ? effMonths : null,
        thesis: thesis.trim(),
        entry_reason: side === "BUY" ? entryReason.trim() : "",
        exit_reason: side === "SELL" ? entryReason.trim() : "",
        risk_factors: riskFactors.trim(),
        market_conditions: marketConditions.trim(),
        conviction,
        emotional_state: emotionalState,
        mistake_tags: mistakeTags,
      });
      setPlacedOrder(order);
      setIdempotencyKey(generateIdempotencyKey());
      void refreshPortfolios();
      void refreshPreview();
      void loadPortfolioSymbolContext();
    } catch (err) {
      setOrderError(err);
    } finally {
      setPlacingOrder(false);
    }
  }

  async function handleProcessResting() {
    if (!activePortfolioId) return;
    try {
      await quantApi.processRestingOrders(activePortfolioId);
      void refreshPortfolios();
      void loadPortfolioSymbolContext();
    } catch {
      /* handled cleanly */
    }
  }

  async function handleCancelResting(orderId: string) {
    try {
      await quantApi.cancelOrder(orderId);
      void refreshPortfolios();
      void loadPortfolioSymbolContext();
    } catch {
      /* ignore */
    }
  }

  const latestInd = candles?.indicators?.[candles.indicators.length - 1];
  const dayLow = toNum(quote?.day_low);
  const dayHigh = toNum(quote?.day_high);
  const dayPctPos =
    dayHigh > dayLow
      ? Math.min(100, Math.max(0, ((ltp - dayLow) / (dayHigh - dayLow)) * 100))
      : 50;
  const w52Low = toNum(quote?.week52_low);
  const w52High = toNum(quote?.week52_high);
  const w52PctPos =
    w52High > w52Low
      ? Math.min(100, Math.max(0, ((ltp - w52Low) / (w52High - w52Low)) * 100))
      : 50;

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
    const next = isSymbolPinned
      ? preferences.pinned_symbol_tabs.filter((s) => s !== selectedSymbol)
      : [...preferences.pinned_symbol_tabs, selectedSymbol].slice(0, 10);
    void updatePreferences({ pinned_symbol_tabs: next });
  }

  const positionLevels = useMemo(() => {
    if (!activeHolding) return undefined;
    return {
      avgEntry: toNum(activeHolding.avg_entry_price),
      stopLoss: activeHolding.planned_sl ? toNum(activeHolding.planned_sl) : null,
      target: activeHolding.planned_target
        ? toNum(activeHolding.planned_target)
        : null,
    };
  }, [activeHolding]);

  function renderOrderForm() {
    return (
      <form onSubmit={handleSubmitOrder} className="space-y-3 text-xs">
        <div className="flex items-center justify-between border-b border-subtle pb-2">
          <div>
            <h2 className="flex items-center text-xs font-bold uppercase tracking-wider text-ink-primary">
              <span
                title="Drag panel to rearrange Trade Terminal"
                className="w-0 overflow-hidden cursor-grab text-ink-muted opacity-0 transition-all group-hover:mr-1.5 group-hover:w-3.5 group-hover:opacity-80 active:cursor-grabbing"
              >
                <GripVertical className="h-3.5 w-3.5" />
              </span>
              Order Ticket · {selectedSymbol}
            </h2>
            <p className="text-[10px] text-ink-muted">
              Cash: <span className="num-mono text-ink-primary">{formatINR(activePortfolio?.cash_balance)}</span>
            </p>
          </div>
          <span className="inline-flex items-center gap-1 rounded bg-elevated px-2 py-0.5 font-mono text-[10px] text-ink-muted">
            <ShieldCheck className="h-3 w-3 text-emerald-400" />
            Idempotent
            <ExplainBadge topic="idempotency" />
          </span>
        </div>

        {/* BUY / SELL Selector */}
        <div className="grid grid-cols-2 gap-2">
          <button
            type="button"
            onClick={() => setSide("BUY")}
            className={cn(
              "rounded-md border py-2 font-bold tracking-wide transition",
              side === "BUY"
                ? "border-emerald-500 bg-emerald-500 text-slate-950 shadow-sm"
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
                ? "border-rose-500 bg-rose-500 text-white shadow-sm"
                : "border-subtle bg-elevated text-ink-secondary hover:text-ink-primary"
            )}
          >
            SELL
          </button>
        </div>

        {/* Current Holdings Context & Partial Exit Buttons when SELLing */}
        {side === "SELL" && (
          <div className="rounded-lg border border-subtle bg-elevated/80 p-2.5 space-y-2">
            {activeHolding ? (
              <>
                <div className="flex items-center justify-between text-[11px]">
                  <span className="font-semibold text-ink-primary">
                    Held: {toNum(activeHolding.quantity)} shares ({activeHolding.segment})
                  </span>
                  <span className="num-mono text-ink-muted">
                    Avg {formatINR(activeHolding.avg_entry_price)}
                  </span>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-1 text-[10px] text-ink-muted">
                  <span>
                    {
                      formatHoldingDuration(
                        activeHolding.days_held,
                        activeHolding.intended_holding_months
                      ).heldLabel
                    }
                  </span>
                  <span
                    className={cn(
                      "num-mono font-semibold",
                      toNum(activeHolding.unrealized_pnl) >= 0
                        ? "text-emerald-400"
                        : "text-rose-400"
                    )}
                  >
                    Unrealized: {formatSignedINR(activeHolding.unrealized_pnl)}
                  </span>
                </div>
                <div className="grid grid-cols-4 gap-1.5">
                  {[25, 50, 75, 100].map((pct) => {
                    const held = toNum(activeHolding.quantity);
                    const calcQty =
                      pct === 100
                        ? held
                        : Math.max(1, Math.floor((held * pct) / 100));
                    return (
                      <button
                        key={pct}
                        type="button"
                        onClick={() => setQuantity(String(calcQty))}
                        className="rounded border border-subtle bg-canvas py-1 font-mono text-[10px] font-semibold text-ink-secondary hover:border-rose-500/50 hover:text-rose-300"
                      >
                        {pct === 100 ? "100%" : `${pct}%`}
                      </button>
                    );
                  })}
                </div>
                {estimatedSellPnl !== null && (
                  <div className="flex items-center justify-between border-t border-subtle/60 pt-1.5 text-[11px] num-mono">
                    <span className="text-ink-muted">Est. Realized Net P&L</span>
                    <span
                      className={cn(
                        "font-bold",
                        estimatedSellPnl >= 0 ? "text-emerald-400" : "text-rose-400"
                      )}
                    >
                      {formatSignedINR(estimatedSellPnl)}
                    </span>
                  </div>
                )}
              </>
            ) : (
              <div className="text-[11px] text-amber-300">
                You currently hold 0 shares of {selectedSymbol} in this portfolio. Switch to BUY to accumulate first.
              </div>
            )}
          </div>
        )}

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
              <option value="CNC">CNC (Delivery / Positional)</option>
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
              <option value="STOP_LIMIT">STOP LIMIT</option>
            </select>
          </div>
        </div>

        {/* Trigger / Limit Prices */}
        {(orderType === "STOP" || orderType === "STOP_LIMIT") && (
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
        {(orderType === "LIMIT" || orderType === "STOP_LIMIT") && (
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

        {/* Positional Holding Duration Tracker (BUY Only, non-forced preference) */}
        {side === "BUY" && (
          <div className="rounded-lg border border-subtle bg-elevated/50 p-2.5 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1 text-[11px] font-semibold text-ink-secondary">
                <Clock className="h-3 w-3 text-brand" />
                Intended Holding Duration
              </span>
              <span className="text-[10px] text-ink-muted">Non-forced tracker</span>
            </div>
            <div className="flex flex-wrap gap-1">
              {HOLDING_HORIZONS.map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => {
                    setIntendedMonths(m);
                    setCustomMonths("");
                  }}
                  className={cn(
                    "rounded border px-2 py-0.5 font-mono text-[10px] font-medium transition",
                    intendedMonths === m && !customMonths
                      ? "border-brand bg-brand/20 text-brand"
                      : "border-subtle bg-canvas text-ink-secondary hover:text-ink-primary"
                  )}
                >
                  {m}m
                </button>
              ))}
              <input
                type="number"
                min="1"
                max="120"
                placeholder="Custom mo"
                value={customMonths}
                onChange={(e) => {
                  setCustomMonths(e.target.value);
                  if (Number(e.target.value) >= 1) {
                    setIntendedMonths(Number(e.target.value));
                  }
                }}
                className="input-terminal num-mono w-20 px-1.5 py-0.5 text-[10px]"
              />
            </div>
            <p className="text-[10px] text-ink-muted">
              Tracks positional horizon progress — never auto-exits your shares.
            </p>
          </div>
        )}

        {/* Quantity + Risk-Based Position Sizer + SL / Target */}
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
                  rr.isValid && rr.ratio >= 2
                    ? "text-emerald-400"
                    : rr.isValid
                      ? "text-amber-400"
                      : "text-rose-400"
                )}
              >
                {rr.isValid ? `1 : ${rr.ratio}` : "Invalid SL/Target"}
              </span>
            </div>
          )}
        </div>

        {/* Slippage & Partial Fill */}
        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="mb-1 flex items-center text-[10px] text-ink-muted">
              Slippage (bps) <ExplainBadge topic="slippage" />
            </label>
            <input
              type="number"
              min="0"
              max="200"
              value={slippageBps}
              onChange={(e) => setSlippageBps(e.target.value)}
              className="input-terminal num-mono w-full px-2 py-1"
            />
          </div>
          <div>
            <label className="mb-1 block text-[10px] text-ink-muted">
              Liquidity Fill Cap %
            </label>
            <input
              type="number"
              min="1"
              max="100"
              value={maxFillPct}
              onChange={(e) => setMaxFillPct(e.target.value)}
              className="input-terminal num-mono w-full px-2 py-1"
            />
          </div>
        </div>

        {/* Live NSE Charge & Tax Breakdown */}
        <div className="rounded-lg border border-subtle bg-canvas p-2.5 space-y-1.5">
          <div className="flex items-center justify-between text-[11px]">
            <span className="font-semibold text-ink-secondary">
              Simulated Charges Preview
            </span>
            {previewLoading ? (
              <span className="text-[10px] text-ink-muted">Calculating...</span>
            ) : (
              preview && (
                <FreshnessBadge tier={preview.data_freshness} source={preview.data_source} compact />
              )
            )}
          </div>

          {previewError && (
            <div className="text-[11px] text-amber-400">{previewError}</div>
          )}

          {preview && (
            <>
              <div className="grid grid-cols-2 gap-x-3 gap-y-0.5 text-[11px] num-mono">
                <span className="text-ink-muted">Est. Fill Price</span>
                <span className="text-right text-ink-primary">
                  {formatINR(preview.estimated_fill_price)}
                </span>
                <span className="text-ink-muted">Order Turnover</span>
                <span className="text-right text-ink-primary">
                  {formatINR(preview.gross_value)}
                </span>
                <span className="text-ink-muted">Brokerage + STT + GST</span>
                <span className="text-right text-amber-400">
                  {formatINR(preview.charges.total)}
                </span>
                <span className="font-semibold text-ink-primary">Net Cash Impact</span>
                <span
                  className={cn(
                    "text-right font-bold",
                    toNum(preview.net_cash_impact) < 0 ? "text-rose-400" : "text-emerald-400"
                  )}
                >
                  {formatINR(preview.net_cash_impact)}
                </span>
              </div>

              {preview.warnings.length > 0 && (
                <div className="mt-1 space-y-1 rounded border border-amber-500/30 bg-amber-500/10 p-2 text-[10px] text-amber-300">
                  {preview.warnings.map((w, idx) => (
                    <div key={idx}>• {w}</div>
                  ))}
                </div>
              )}
            </>
          )}
        </div>

        {/* Investment Thesis & Positional Journal Capture */}
        <details className="rounded-lg border border-subtle bg-elevated/40 p-2.5">
          <summary className="cursor-pointer select-none text-[11px] font-semibold text-ink-secondary hover:text-ink-primary">
            Positional Thesis, Risk & Psychology Journal (Optional)
          </summary>
          <div className="mt-2.5 space-y-2">
            <select
              value={strategyId}
              onChange={(e) => setStrategyId(e.target.value)}
              className="input-terminal w-full px-2 py-1 text-[11px]"
            >
              <option value="">No Playbook Strategy Linked</option>
              {strategies.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} ({s.category})
                </option>
              ))}
            </select>

            <div className="flex items-center justify-between text-[11px]">
              <span className="text-ink-muted">Conviction (1–5)</span>
              <div className="flex gap-1">
                {[1, 2, 3, 4, 5].map((lv) => (
                  <button
                    key={lv}
                    type="button"
                    onClick={() => setConviction(lv)}
                    className={cn(
                      "rounded px-1.5 py-0.5 font-mono text-[10px] transition",
                      conviction >= lv
                        ? "bg-amber-500/20 text-amber-400"
                        : "bg-canvas text-ink-muted"
                    )}
                  >
                    ★
                  </button>
                ))}
              </div>
            </div>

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
              placeholder="Core investment thesis & multi-month catalyst..."
              className="input-terminal w-full px-2.5 py-1.5 text-[11px]"
            />

            <input
              type="text"
              value={entryReason}
              onChange={(e) => setEntryReason(e.target.value)}
              placeholder={side === "BUY" ? "Entry trigger / technical setup..." : "Reason for exit / target hit..."}
              className="input-terminal w-full px-2.5 py-1 text-[11px]"
            />

            <div className="grid grid-cols-2 gap-1.5">
              <input
                type="text"
                value={riskFactors}
                onChange={(e) => setRiskFactors(e.target.value)}
                placeholder="Key risk factors..."
                className="input-terminal w-full px-2 py-1 text-[11px]"
              />
              <input
                type="text"
                value={marketConditions}
                onChange={(e) => setMarketConditions(e.target.value)}
                placeholder="Market regime / conditions..."
                className="input-terminal w-full px-2 py-1 text-[11px]"
              />
            </div>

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
        </details>

        <ErrorBanner error={orderError} />

        {placedOrder && (
          <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 p-2.5 text-xs">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1.5 font-semibold text-emerald-300">
                <CheckCircle2 className="h-4 w-4" />
                Virtual Order Accepted ({placedOrder.symbol})
              </span>
              <OrderStatusBadge status={placedOrder.status} />
            </div>
            <div className="mt-1 num-mono text-[11px] text-ink-secondary">
              Filled {toNum(placedOrder.filled_quantity)} / {toNum(placedOrder.quantity)} · Key #
              {placedOrder.idempotency_key.slice(0, 8)}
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
          <span>Paper Execution · ₹0 Real Capital</span>
        </div>
      </form>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
      {/* Left Symbol Rail (Draggable Pane) */}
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
          "group panel flex flex-col p-3 xl:col-span-3 xl:max-h-[calc(100vh-140px)] transition",
          overPanel === "watchlist" && "ring-2 ring-brand",
          dragPanel === "watchlist" && "opacity-60"
        )}
      >
        <div className="mb-2 flex items-center justify-between">
          <h2 className="flex items-center text-xs font-bold uppercase tracking-wider text-ink-primary">
            <span
              title="Drag panel to rearrange Trade Terminal"
              className="w-0 overflow-hidden cursor-grab text-ink-muted opacity-0 transition-all group-hover:mr-1.5 group-hover:w-3.5 group-hover:opacity-80 active:cursor-grabbing"
            >
              <GripVertical className="h-3.5 w-3.5" />
            </span>
            NSE / BSE Universe
          </h2>
          <Link href="/watchlist" className="text-[10px] font-medium text-brand hover:underline">
            My Watchlists →
          </Link>
        </div>

        <div className="relative mb-2">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-ink-muted" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search symbol, sector, NIFTY..."
            className="input-terminal w-full py-1.5 pl-8 pr-2.5 text-xs"
          />
        </div>

        {searching && (
          <div className="mb-1.5 text-[10px] text-ink-muted">Searching catalog...</div>
        )}

        <div className="flex-1 space-y-1 overflow-y-auto pr-0.5 max-h-[300px] xl:max-h-none">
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

      {/* Center Stock Telemetry + Interactive TradingView Chart (Draggable Pane) */}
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

        {/* Stock Header + Direct In-Chart BUY / SELL Trade Triggers */}
        <div className="panel p-3.5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-1.5">
                <span
                  title="Drag panel to rearrange Trade Terminal"
                  className="w-0 overflow-hidden cursor-grab text-ink-muted opacity-0 transition-all group-hover:w-3.5 group-hover:opacity-80 active:cursor-grabbing"
                >
                  <GripVertical className="h-3.5 w-3.5" />
                </span>
                <h1 className="font-mono text-lg font-bold text-ink-primary">
                  {selectedSymbol}
                </h1>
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
                <button
                  type="button"
                  onClick={togglePinActiveSymbol}
                  className={cn(
                    "inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-medium transition",
                    isSymbolPinned
                      ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300"
                      : "border-subtle bg-elevated text-ink-muted hover:border-brand/50 hover:text-brand"
                  )}
                >
                  <Pin className="h-2.5 w-2.5" />
                  {isSymbolPinned ? "Pinned" : "Pin"}
                </button>
                <button
                  type="button"
                  onClick={() => void handleQuickAddToWatchlist()}
                  className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-1.5 py-0.5 text-[10px] font-medium text-ink-secondary hover:border-brand/50 hover:text-brand"
                >
                  <BookmarkPlus className="h-2.5 w-2.5" />
                  Watchlist
                </button>
              </div>
              <p className="mt-0.5 truncate text-xs text-ink-secondary">
                {quote?.company_name ?? "Loading company metadata..."}
              </p>
              {watchlistSavedMsg && (
                <p className="mt-1 text-[10px] font-medium text-emerald-400">
                  {watchlistSavedMsg}
                </p>
              )}
            </div>

            {/* Live Price + In-Chart Direct BUY / SELL Action Strip */}
            <div className="flex flex-col items-end gap-2">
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
              </div>

              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => openChartAction("BUY")}
                  className="rounded-md bg-emerald-500 px-3.5 py-1.5 text-xs font-bold text-slate-950 shadow-sm transition hover:bg-emerald-400"
                >
                  BUY
                </button>
                <button
                  type="button"
                  onClick={() => openChartAction("SELL")}
                  className="rounded-md bg-rose-500 px-3.5 py-1.5 text-xs font-bold text-white shadow-sm transition hover:bg-rose-400"
                >
                  SELL
                </button>
                <button
                  type="button"
                  onClick={() => void loadMarketData()}
                  disabled={marketLoading}
                  className="rounded border border-subtle bg-elevated p-1.5 text-ink-secondary hover:text-ink-primary"
                  title="Refresh quote & candles"
                >
                  <RefreshCw className={cn("h-3.5 w-3.5", marketLoading && "animate-spin")} />
                </button>
              </div>
            </div>
          </div>

          {/* Intraday Day Range & 52-Week Range Meters */}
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

          {/* Latest Technical Indicators & Active Position Strip */}
          <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-subtle pt-2.5 text-[11px] num-mono">
            {latestInd ? (
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="rounded bg-elevated px-2 py-0.5 text-sky-400">
                  E20: {latestInd.ema20 ? toNum(latestInd.ema20).toFixed(1) : "—"}
                </span>
                <span className="rounded bg-elevated px-2 py-0.5 text-amber-400">
                  E50: {latestInd.ema50 ? toNum(latestInd.ema50).toFixed(1) : "—"}
                </span>
                <span className="inline-flex items-center rounded bg-elevated px-2 py-0.5 text-ink-primary">
                  RSI: {latestInd.rsi14 ? toNum(latestInd.rsi14).toFixed(1) : "—"}
                  <ExplainBadge topic="rsi" />
                </span>
                <span className="rounded bg-elevated px-2 py-0.5 text-ink-secondary">
                  MACD: {latestInd.macd ? toNum(latestInd.macd).toFixed(2) : "—"}
                </span>
              </div>
            ) : (
              <span className="text-ink-muted">Indicators syncing...</span>
            )}
            <span className="text-[10px] text-ink-muted">
              IST: {formatDateTimeIST(quote?.quote_ts)}
            </span>
          </div>
        </div>

        {/* Full-Control Chart Panel */}
        <div className="panel p-3 space-y-2.5">
          {/* Row 1: Range Presets + Resolution Selector + Chart Mode */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="inline-flex flex-wrap rounded border border-subtle bg-elevated p-0.5 text-[10px]">
              {RANGE_PRESETS.map((preset) => (
                <button
                  key={preset.id}
                  type="button"
                  onClick={() => handleSelectPreset(preset)}
                  className={cn(
                    "rounded px-2 py-0.5 font-mono font-semibold transition",
                    activeRange === preset.id
                      ? "bg-brand text-slate-950"
                      : "text-ink-secondary hover:text-ink-primary"
                  )}
                >
                  {preset.id}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-1.5">
              <select
                aria-label="Candle resolution"
                value={timeframe}
                onChange={(e) =>
                  handleSelectManualTimeframe(e.target.value as ChartTimeframe)
                }
                className="input-terminal py-0.5 pl-2 pr-5 font-mono text-[11px]"
              >
                <option value="5m">5m</option>
                <option value="15m">15m</option>
                <option value="1h">1h</option>
                <option value="1d">1D</option>
                <option value="1wk">1W</option>
                <option value="1mo">1M</option>
              </select>

              <div className="inline-flex rounded border border-subtle bg-elevated p-0.5 text-[10px]">
                <button
                  type="button"
                  onClick={() => setChartType("candlestick")}
                  title="Candlestick Chart"
                  className={cn(
                    "rounded px-1.5 py-0.5",
                    chartType === "candlestick"
                      ? "bg-brand text-slate-950"
                      : "text-ink-muted hover:text-ink-primary"
                  )}
                >
                  <CandlestickChart className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => setChartType("line")}
                  title="Line Chart"
                  className={cn(
                    "rounded px-1.5 py-0.5",
                    chartType === "line"
                      ? "bg-brand text-slate-950"
                      : "text-ink-muted hover:text-ink-primary"
                  )}
                >
                  <LineChart className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => setChartType("area")}
                  title="Area Chart"
                  className={cn(
                    "rounded px-1.5 py-0.5",
                    chartType === "area"
                      ? "bg-brand text-slate-950"
                      : "text-ink-muted hover:text-ink-primary"
                  )}
                >
                  <TrendingUp className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          </div>

          {/* Row 2: Technical Indicators + S/R Drawing Tools */}
          <div className="flex flex-wrap items-center justify-between gap-1.5 text-[10px]">
            <div className="flex flex-wrap items-center gap-1">
              {[
                { label: "EMA20", active: showEma20, toggle: () => setShowEma20((v) => !v), cls: "border-sky-500/40 bg-sky-500/15 text-sky-400" },
                { label: "EMA50", active: showEma50, toggle: () => setShowEma50((v) => !v), cls: "border-amber-500/40 bg-amber-500/15 text-amber-400" },
                { label: "EMA100", active: showEma100, toggle: () => setShowEma100((v) => !v), cls: "border-purple-500/40 bg-purple-500/15 text-purple-400" },
                { label: "EMA200", active: showEma200, toggle: () => setShowEma200((v) => !v), cls: "border-pink-500/40 bg-pink-500/15 text-pink-400" },
                { label: "SMA20", active: showSma20, toggle: () => setShowSma20((v) => !v), cls: "border-cyan-500/40 bg-cyan-500/15 text-cyan-400" },
                { label: "SMA50", active: showSma50, toggle: () => setShowSma50((v) => !v), cls: "border-yellow-500/40 bg-yellow-500/15 text-yellow-400" },
                { label: "SMA200", active: showSma200, toggle: () => setShowSma200((v) => !v), cls: "border-rose-500/40 bg-rose-500/15 text-rose-400" },
                { label: "BB(20)", active: showBollinger, toggle: () => setShowBollinger((v) => !v), cls: "border-slate-400/40 bg-slate-400/15 text-ink-primary" },
                { label: "Vol", active: showVolume, toggle: () => setShowVolume((v) => !v), cls: "border-emerald-500/40 bg-emerald-500/15 text-emerald-400" },
                { label: "RSI(14)", active: showRsi, toggle: () => setShowRsi((v) => !v), cls: "border-purple-500/40 bg-purple-500/15 text-purple-300" },
                { label: "MACD", active: showMacd, toggle: () => setShowMacd((v) => !v), cls: "border-sky-500/40 bg-sky-500/15 text-sky-300" },
              ].map((ind) => (
                <button
                  key={ind.label}
                  type="button"
                  onClick={ind.toggle}
                  className={cn(
                    "rounded border px-1.5 py-0.5 font-medium transition",
                    ind.active ? ind.cls : "border-subtle text-ink-muted hover:text-ink-primary"
                  )}
                >
                  {ind.label}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setDrawingLineMode((v) => !v)}
                className={cn(
                  "inline-flex items-center gap-1 rounded border px-2 py-0.5 font-medium transition",
                  drawingLineMode
                    ? "border-amber-400 bg-amber-500/20 text-amber-300"
                    : "border-subtle bg-elevated text-ink-secondary hover:text-ink-primary"
                )}
              >
                <Minus className="h-3 w-3" />
                {drawingLineMode ? "Click Chart..." : "H-Line S/R"}
              </button>
              {symbolHLines.length > 0 && (
                <button
                  type="button"
                  onClick={handleClearHLines}
                  title="Clear drawn support/resistance lines"
                  className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-1.5 py-0.5 text-ink-muted hover:text-rose-400"
                >
                  <Trash2 className="h-3 w-3" />
                  {symbolHLines.length}
                </button>
              )}
            </div>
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
              showVolume={showVolume}
              showRsi={showRsi}
              showMacd={showMacd}
              trades={symbolTrades}
              positionLevels={positionLevels}
              horizontalLines={symbolHLines}
              drawingLineMode={drawingLineMode}
              onAddHorizontalLine={handleAddHorizontalLine}
              onSelectTrade={(tr) => setSelectedTradeMarker(tr)}
              height={395}
            />
          ) : (
            <div className="flex h-[395px] items-center justify-center rounded-lg border border-dashed border-subtle text-xs text-ink-muted">
              {marketLoading
                ? `Loading ${selectedSymbol} ${timeframe} market candles...`
                : "No candle bars available for this symbol/timeframe."}
            </div>
          )}

          {/* Clicked Execution Marker Detail Banner */}
          {selectedTradeMarker && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-brand/40 bg-brand/10 px-3 py-2 text-xs">
              <div>
                <span
                  className={cn(
                    "font-bold",
                    selectedTradeMarker.side === "BUY"
                      ? "text-emerald-400"
                      : "text-rose-400"
                  )}
                >
                  {selectedTradeMarker.side} {toNum(selectedTradeMarker.quantity)} {selectedTradeMarker.symbol}
                </span>{" "}
                @ <span className="num-mono font-semibold">{formatINR(selectedTradeMarker.execution_price)}</span>{" "}
                <span className="text-ink-muted">
                  ({formatDateTimeIST(selectedTradeMarker.executed_at)} · Fees {formatINR(selectedTradeMarker.charges)})
                </span>
                {selectedTradeMarker.side === "SELL" && (
                  <span
                    className={cn(
                      "ml-2 num-mono font-bold",
                      toNum(selectedTradeMarker.realized_net_pnl) >= 0
                        ? "text-emerald-400"
                        : "text-rose-400"
                    )}
                  >
                    Net P&L {formatSignedINR(selectedTradeMarker.realized_net_pnl)}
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

        {/* Resting Orders & Permanent Symbol Executions */}
        <div className="panel p-3 space-y-2.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 font-semibold text-ink-primary">
              <Sparkles className="h-3.5 w-3.5 text-brand" />
              <span>
                {selectedSymbol} Executions ({symbolTrades.length}) &amp; Open Orders ({openOrders.length})
              </span>
            </div>
            <div className="flex items-center gap-2">
              {openOrders.length > 0 && (
                <button
                  type="button"
                  onClick={() => void handleProcessResting()}
                  className="rounded border border-brand/40 bg-brand/15 px-2 py-0.5 text-[10px] font-semibold text-brand hover:bg-brand/25"
                >
                  Trigger Limit/Stop Check
                </button>
              )}
              <Link href="/history" className="text-[11px] font-medium text-brand hover:underline">
                Full Trade History →
              </Link>
            </div>
          </div>

          {openOrders.length > 0 && (
            <div className="space-y-1">
              {openOrders.slice(0, 4).map((o) => (
                <div
                  key={o.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded border border-amber-500/30 bg-amber-500/5 px-2.5 py-1.5 text-[11px]"
                >
                  <div>
                    <span className="font-mono font-bold text-ink-primary">{o.symbol}</span>{" "}
                    <span className={o.side === "BUY" ? "text-emerald-400" : "text-rose-400"}>
                      {o.side} {toNum(o.quantity)}
                    </span>{" "}
                    <span className="text-ink-muted">
                      ({o.order_type}
                      {o.stop_price ? ` SL ₹${o.stop_price}` : ""}
                      {o.limit_price ? ` Lmt ₹${o.limit_price}` : ""})
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => void handleCancelResting(o.id)}
                    className="rounded border border-subtle bg-canvas px-2 py-0.5 text-[10px] text-rose-400 hover:border-rose-500/40"
                  >
                    Cancel
                  </button>
                </div>
              ))}
            </div>
          )}

          {symbolTrades.length === 0 ? (
            <p className="text-[11px] text-ink-muted">
              No past virtual executions on {selectedSymbol} yet. Placed orders appear permanently on the chart as B/S markers.
            </p>
          ) : (
            <div className="space-y-1 max-h-40 overflow-y-auto">
              {symbolTrades.slice(0, 6).map((tr) => (
                <button
                  key={tr.trade_id}
                  type="button"
                  onClick={() => setSelectedTradeMarker(tr)}
                  className="flex w-full items-center justify-between rounded border border-subtle bg-elevated/40 px-2.5 py-1.5 text-left text-[11px] hover:border-brand/40"
                >
                  <div className="flex items-center gap-2">
                    <span
                      className={cn(
                        "rounded px-1.5 py-0.5 font-mono text-[10px] font-bold",
                        tr.side === "BUY"
                          ? "bg-emerald-500/15 text-emerald-400"
                          : "bg-rose-500/15 text-rose-400"
                      )}
                    >
                      {tr.side}
                    </span>
                    <span className="num-mono font-semibold text-ink-primary">
                      {toNum(tr.quantity)} @ {formatINR(tr.execution_price)}
                    </span>
                    {tr.intended_holding_months && (
                      <span className="rounded bg-canvas px-1.5 py-0.5 font-mono text-[9px] text-sky-400">
                        {tr.intended_holding_months}m
                      </span>
                    )}
                  </div>
                  <div className="text-right num-mono">
                    {tr.side === "SELL" && (
                      <div
                        className={cn(
                          "font-semibold",
                          toNum(tr.realized_net_pnl) >= 0 ? "text-emerald-400" : "text-rose-400"
                        )}
                      >
                        {formatSignedINR(tr.realized_net_pnl)}
                      </div>
                    )}
                    <div className="text-[10px] text-ink-muted">
                      {formatDateTimeIST(tr.executed_at)}
                    </div>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Right Desktop Order Ticket (Draggable Pane) */}
      <section
        id="order-ticket-panel"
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
        {renderOrderForm()}
      </section>

      {/* Mobile Bottom Sheet Order Drawer */}
      {mobileOrderDrawerOpen && (
        <div className="fixed inset-0 z-50 flex items-end bg-black/65 xl:hidden">
          <div className="max-h-[90vh] w-full overflow-y-auto rounded-t-2xl border-t border-subtle bg-surface p-4 shadow-2xl">
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-bold text-ink-primary">
                <Activity className="h-4 w-4 text-brand" />
                Quick Trade Sheet · {selectedSymbol}
              </div>
              <button
                type="button"
                onClick={() => setMobileOrderDrawerOpen(false)}
                className="rounded-full bg-elevated p-1.5 text-ink-muted hover:text-ink-primary"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            {renderOrderForm()}
          </div>
        </div>
      )}
    </div>
  );
}

export default function DeskPage() {
  return (
    <Suspense
      fallback={
        <div className="panel p-8 text-center text-xs text-ink-muted">
          Initializing Positional Trade Terminal...
        </div>
      }
    >
      <TradeDeskInner />
    </Suspense>
  );
}
