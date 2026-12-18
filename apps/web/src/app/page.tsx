"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowDownLeft,
  ArrowUpRight,
  BookOpen,
  CandlestickChart,
  CheckCircle2,
  Clock,
  Globe2,
  GripVertical,
  History,
  Play,
  Plus,
  RefreshCw,
  ShieldAlert,
  Star,
  UserPlus,
  Wallet,
  X,
} from "lucide-react";
import { BrandLogo } from "@/components/BrandLogo";
import { ErrorBanner } from "@/components/ErrorBanner";
import { ExplainBadge } from "@/components/ExplainBadge";
import {
  FreshnessBadge,
  OrderStatusBadge,
  SegmentBadge,
  SideBadge,
} from "@/components/FreshnessBadge";
import { EquityCurveChart } from "@/components/LightweightChart";
import { PortfolioCreateModal } from "@/components/PortfolioCreateModal";
import { CardGridSkeleton, TableSkeleton } from "@/components/Skeleton";
import { useWorkspace } from "@/context/WorkspaceContext";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import {
  formatDateTimeIST,
  formatHoldingDuration,
  formatINR,
  formatPct,
  formatSignedINR,
  generateIdempotencyKey,
  toNum,
} from "@/lib/format";
import { reorderItems } from "@/lib/workspacePrefs";
import type {
  JournalEntryRecord,
  MarketOverviewResponse,
  OrderRecord,
  PortfolioAnalyticsResponse,
  PortfolioWorkspaceResponse,
  PositionView,
  WatchlistRecord,
} from "@/types/api";

export default function HomeDashboardPage() {
  const {
    activePortfolioId,
    activePortfolio,
    portfoliosLoading,
    createPortfolio,
    refreshPortfolios,
    preferences,
    updatePreferences,
    setAuthModalOpen,
    marketStatus,
  } = useWorkspace();

  const [dragSection, setDragSection] = useState<string | null>(null);
  const [overSection, setOverSection] = useState<string | null>(null);

  const [workspace, setWorkspace] = useState<PortfolioWorkspaceResponse | null>(null);
  const [analytics, setAnalytics] = useState<PortfolioAnalyticsResponse | null>(null);
  const [journals, setJournals] = useState<JournalEntryRecord[]>([]);
  const [marketOverview, setMarketOverview] = useState<MarketOverviewResponse | null>(null);
  const [watchlists, setWatchlists] = useState<WatchlistRecord[]>([]);

  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<unknown>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [ordersTab, setOrdersTab] = useState<"RESTING" | "ALL">("RESTING");
  const [createModalOpen, setCreateModalOpen] = useState(false);

  // Funds modal
  const [fundsModalOpen, setFundsModalOpen] = useState(false);
  const [fundsType, setFundsType] = useState<"DEPOSIT" | "WITHDRAW">("DEPOSIT");
  const [fundsAmount, setFundsAmount] = useState("25000");
  const [fundsNote, setFundsNote] = useState("Positional SIP Allocation");
  const [fundsBusy, setFundsBusy] = useState(false);
  const [busyOrderId, setBusyOrderId] = useState<string | null>(null);
  const [closingPositionId, setClosingPositionId] = useState<string | null>(null);
  const [processingResting, setProcessingResting] = useState(false);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const ovPromise = quantApi.getMarketOverview().catch(() => null);
      const wlPromise = quantApi.listWatchlists(true).catch(() => [] as WatchlistRecord[]);

      if (!activePortfolioId) {
        const [ov, wls] = await Promise.all([ovPromise, wlPromise]);
        setMarketOverview(ov);
        setWatchlists(wls);
        setWorkspace(null);
        setAnalytics(null);
        setJournals([]);
        return;
      }

      const [ws, an, jn, ov, wls] = await Promise.all([
        quantApi.getPortfolioSummary(activePortfolioId),
        quantApi.getAnalytics(activePortfolioId).catch(() => null),
        quantApi
          .listJournalEntries({ portfolio_id: activePortfolioId })
          .catch(() => [] as JournalEntryRecord[]),
        ovPromise,
        wlPromise,
      ]);
      setWorkspace(ws);
      setAnalytics(an);
      setJournals(jn);
      setMarketOverview(ov);
      setWatchlists(wls);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [activePortfolioId]);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  async function handleQuickDefaultPortfolio() {
    setError(null);
    try {
      await createPortfolio({
        name: "Positional Core Book",
        market: "NSE",
        initial_capital: 100000,
        charge_profile: "NSE_CNC",
        max_trade_risk_pct: 1.5,
        daily_loss_limit_pct: 3.0,
        max_sector_exposure_pct: 35.0,
      });
    } catch (err) {
      setError(err);
    }
  }

  async function handleFundsSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!activePortfolioId) return;
    const amt = Number(fundsAmount);
    if (!Number.isFinite(amt) || amt <= 0) {
      setError("Amount must be greater than ₹0.");
      return;
    }
    setFundsBusy(true);
    setError(null);
    try {
      await quantApi.adjustFunds(activePortfolioId, {
        entry_type: fundsType,
        amount: amt,
        note: fundsNote.trim(),
      });
      setFundsModalOpen(false);
      setActionMsg(
        `Virtual ${fundsType === "DEPOSIT" ? "deposit" : "withdrawal"} of ${formatINR(amt)} recorded.`
      );
      await Promise.all([loadDashboard(), refreshPortfolios()]);
    } catch (err) {
      setError(err);
    } finally {
      setFundsBusy(false);
    }
  }

  async function handleCancelOrder(orderId: string) {
    setBusyOrderId(orderId);
    setError(null);
    try {
      await quantApi.cancelOrder(orderId);
      setActionMsg(`Order ${orderId.slice(0, 8)} cancelled.`);
      await loadDashboard();
    } catch (err) {
      setError(err);
    } finally {
      setBusyOrderId(null);
    }
  }

  async function handleProcessResting() {
    if (!activePortfolioId) return;
    setProcessingResting(true);
    setError(null);
    try {
      await quantApi.processRestingOrders(activePortfolioId);
      setActionMsg("Evaluated resting LIMIT / STOP orders against latest market quotes.");
      await Promise.all([loadDashboard(), refreshPortfolios()]);
    } catch (err) {
      setError(err);
    } finally {
      setProcessingResting(false);
    }
  }

  async function handleQuickClosePosition(pos: PositionView) {
    if (!activePortfolioId) return;
    setClosingPositionId(pos.id);
    setError(null);
    try {
      await quantApi.placeOrder({
        portfolio_id: activePortfolioId,
        symbol: pos.symbol,
        exchange: pos.exchange,
        segment: pos.segment,
        side: "SELL",
        order_type: "MARKET",
        quantity: pos.quantity,
        idempotency_key: generateIdempotencyKey(),
        thesis: "Quick market exit from Home Dashboard.",
        exit_reason: "Market exit from Home Dashboard.",
        conviction: 3,
        emotional_state: "CALM",
      });
      setActionMsg(`Closed ${pos.quantity} shares of ${pos.symbol} at market.`);
      await Promise.all([loadDashboard(), refreshPortfolios()]);
    } catch (err) {
      setError(err);
    } finally {
      setClosingPositionId(null);
    }
  }

  if (!portfoliosLoading && !activePortfolioId) {
    return (
      <div className="mx-auto max-w-4xl space-y-5 py-8">
        <ErrorBanner error={error} onRetry={loadDashboard} />
        <div className="panel overflow-hidden">
          <div className="border-b border-subtle bg-gradient-to-r from-brand/10 via-surface to-emerald-500/10 p-7 text-center">
            <div className="mx-auto mb-3 flex justify-center">
              <BrandLogo size={48} />
            </div>
            <h1 className="text-xl font-bold tracking-tight text-ink-primary">
              Welcome to Vijay TradeLab
            </h1>
            <p className="mx-auto mt-2 max-w-xl text-xs leading-relaxed text-ink-secondary">
              Launch a ₹1,00,000+ virtual NSE/BSE positional portfolio built for chart-based trading,
              multi-month holding horizon tracking, authentic Indian charge calculations, permanent
              multi-year trade history, and look-ahead-free strategy backtesting.
            </p>
            <div className="mt-5 flex flex-wrap items-center justify-center gap-3">
              <button
                type="button"
                onClick={() => void handleQuickDefaultPortfolio()}
                className="inline-flex items-center gap-2 rounded-md bg-brand px-4 py-2 text-xs font-semibold text-slate-950 hover:opacity-90"
              >
                <Plus className="h-4 w-4" />
                Create ₹1,00,000 Virtual Portfolio
              </button>
              <button
                type="button"
                onClick={() => setCreateModalOpen(true)}
                className="inline-flex items-center gap-2 rounded-md border border-subtle bg-elevated px-4 py-2 text-xs font-medium text-ink-primary hover:border-brand/50"
              >
                Custom Risk &amp; Capital Setup
              </button>
              <button
                type="button"
                onClick={() => setAuthModalOpen(true)}
                className="inline-flex items-center gap-2 rounded-md border border-brand/40 bg-brand/10 px-4 py-2 text-xs font-medium text-brand hover:bg-brand/20"
              >
                <UserPlus className="h-4 w-4" />
                Switch / Create Account
              </button>
            </div>
          </div>
          <div className="grid grid-cols-1 divide-y divide-subtle text-xs sm:grid-cols-3 sm:divide-x sm:divide-y-0">
            <div className="p-4">
              <div className="font-semibold text-ink-primary">Chart-Based Execution</div>
              <p className="mt-1 text-ink-muted">
                Place BUY &amp; SELL orders directly from TradingView charts with 2m–15m holding goal tracking.
              </p>
            </div>
            <div className="p-4">
              <div className="font-semibold text-ink-primary">Permanent Multi-Year Ledger</div>
              <p className="mt-1 text-ink-muted">
                Every virtual fill and journal reflection persists permanently across months &amp; years.
              </p>
            </div>
            <div className="p-4">
              <div className="font-semibold text-ink-primary">100% Free &amp; Honest Data</div>
              <p className="mt-1 text-ink-muted">
                Zero fabricated prices. Real NSE/BSE quotes, clearly tagged LIVE, DELAYED, or EOD.
              </p>
            </div>
          </div>
        </div>
        <PortfolioCreateModal
          open={createModalOpen}
          onClose={() => setCreateModalOpen(false)}
        />
      </div>
    );
  }

  const summary = workspace?.summary ?? activePortfolio;
  const positions = workspace?.positions ?? [];
  const orders = workspace?.orders ?? [];
  const riskWarnings = workspace?.risk_warnings ?? [];

  const restingOrders = orders.filter(
    (o) => o.status === "OPEN" || o.status === "PARTIAL"
  );
  const shownOrders = ordersTab === "RESTING" ? restingOrders : orders.slice(0, 15);
  const totalPnl = summary
    ? toNum(summary.realized_pnl) + toNum(summary.unrealized_pnl)
    : 0;
  const topWatchlistItems = watchlists.flatMap((w) => w.items).slice(0, 6);

  function handleOverviewDrop(targetId: string) {
    if (dragSection && dragSection !== targetId) {
      const next = reorderItems(
        preferences.overview_panel_order,
        dragSection,
        targetId
      );
      void updatePreferences({ overview_panel_order: next });
    }
    setDragSection(null);
    setOverSection(null);
  }

  function sectionOrder(id: string): number {
    const idx = preferences.overview_panel_order.indexOf(id);
    return idx >= 0 ? idx + 1 : 99;
  }

  function dragBind(id: string) {
    return {
      draggable: true,
      onDragStart: (e: React.DragEvent) => {
        setDragSection(id);
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", id);
      },
      onDragOver: (e: React.DragEvent) => {
        e.preventDefault();
        if (dragSection && dragSection !== id) setOverSection(id);
      },
      onDrop: (e: React.DragEvent) => {
        e.preventDefault();
        handleOverviewDrop(id);
      },
      onDragEnd: () => {
        setDragSection(null);
        setOverSection(null);
      },
    };
  }

  return (
    <div className="space-y-4">
      {/* Header Row */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-base font-bold tracking-tight text-ink-primary">
            Home Overview {summary ? `· ${summary.name}` : ""}
          </h1>
          <p className="text-[11px] text-ink-muted">
            Positional equity telemetry, Indian market benchmarks, holdings horizon &amp; executions
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setFundsType("DEPOSIT");
              setFundsModalOpen(true);
            }}
            className="inline-flex items-center gap-1.5 rounded border border-subtle bg-elevated px-2.5 py-1.5 text-xs font-medium text-ink-primary hover:border-brand/50"
          >
            <Wallet className="h-3.5 w-3.5 text-brand" />
            Add / Withdraw Cash
          </button>
          <button
            type="button"
            onClick={() => void loadDashboard()}
            disabled={loading}
            className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2.5 py-1.5 text-xs text-ink-secondary hover:text-ink-primary"
          >
            <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
            Refresh
          </button>
          <Link
            href="/desk"
            className="inline-flex items-center gap-1.5 rounded bg-brand px-3 py-1.5 text-xs font-semibold text-slate-950 hover:opacity-90"
          >
            <CandlestickChart className="h-3.5 w-3.5" />
            Open Trade Terminal
          </Link>
        </div>
      </div>

      {/* Live / Delayed Indian Benchmark Strip */}
      <div className="panel p-2.5">
        <div className="mb-2 flex items-center justify-between text-[11px]">
          <span className="flex items-center gap-1.5 font-semibold text-ink-secondary">
            <Globe2 className="h-3.5 w-3.5 text-brand" />
            Indian Benchmark Indices
            {marketStatus && (
              <span className="rounded bg-elevated px-1.5 py-0.5 font-mono text-[10px] text-ink-muted">
                {marketStatus.status} · {marketStatus.session_window}
              </span>
            )}
          </span>
          <Link href="/markets" className="font-medium text-brand hover:underline">
            Full Market Overview →
          </Link>
        </div>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
          {(marketOverview?.indices ?? []).map((idx) => (
            <Link
              key={idx.symbol}
              href={`/desk?symbol=${encodeURIComponent(idx.symbol)}&exchange=${idx.exchange}`}
              className="rounded-md border border-subtle bg-elevated/60 px-2.5 py-2 transition hover:border-brand/50"
            >
              <div className="flex items-center justify-between text-[10px]">
                <span className="font-bold text-ink-primary">{idx.name}</span>
                {idx.freshness_tier && <FreshnessBadge tier={idx.freshness_tier} compact />}
              </div>
              {idx.available && idx.last_price !== null && idx.last_price !== undefined ? (
                <div className="mt-1 flex items-baseline justify-between gap-1 num-mono">
                  <span className="text-xs font-bold text-ink-primary">
                    {Number(idx.last_price).toLocaleString("en-IN", { maximumFractionDigits: 2 })}
                  </span>
                  <span
                    className={cn(
                      "text-[11px] font-semibold",
                      toNum(idx.change_pct) >= 0
                        ? "text-emerald-600 dark:text-emerald-400"
                        : "text-rose-600 dark:text-rose-400"
                    )}
                  >
                    {formatPct(idx.change_pct)}
                  </span>
                </div>
              ) : (
                <div className="mt-1 text-[10px] text-ink-muted">Quote unavailable</div>
              )}
            </Link>
          ))}
        </div>
      </div>

      <ErrorBanner error={error} onRetry={loadDashboard} />

      {actionMsg && (
        <div className="flex items-center justify-between rounded-xl border border-emerald-200/80 bg-emerald-50 px-3.5 py-2.5 text-xs text-emerald-700 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4" />
            {actionMsg}
          </span>
          <button
            type="button"
            onClick={() => setActionMsg(null)}
            className="text-emerald-700 hover:text-emerald-900 dark:text-emerald-300 dark:hover:text-white"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {(summary?.daily_loss_breached || riskWarnings.length > 0) && (
        <div className="rounded-xl border border-amber-200/80 bg-amber-50 p-3.5 text-xs dark:border-amber-800/70 dark:bg-amber-950/50">
          <div className="flex items-center gap-2 font-semibold text-amber-700 dark:text-amber-300">
            <ShieldAlert className="h-4 w-4" />
            Portfolio Risk &amp; Tilt Guard Notifications
          </div>
          <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-ink-secondary">
            {riskWarnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {loading && !workspace ? (
        <div className="space-y-4">
          <CardGridSkeleton cards={4} />
          <TableSkeleton rows={4} />
        </div>
      ) : null}

      <div className="flex flex-col gap-4">
        {/* KPI Strip */}
        <div
          {...dragBind("kpis")}
          style={{ order: sectionOrder("kpis") }}
          className={cn(
            "group grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 rounded-lg transition",
            overSection === "kpis" && "ring-2 ring-brand p-1",
            dragSection === "kpis" && "opacity-60"
          )}
        >
          <div className="panel card-hover p-4">
            <div className="flex items-center text-xs font-medium text-ink-muted">
              <span
                title="Drag section to rearrange"
                className="w-0 overflow-hidden cursor-grab text-ink-muted opacity-0 transition-all group-hover:mr-1 group-hover:w-3.5 group-hover:opacity-80"
              >
                <GripVertical className="h-3.5 w-3.5" />
              </span>
              Total Net Equity <ExplainBadge topic="net_equity" />
            </div>
            <div className="mt-1.5 num-mono text-2xl font-bold tracking-tight text-ink-primary">
              {formatINR(summary?.net_equity)}
            </div>
            <div className="mt-1 flex items-center justify-between text-xs">
              <span className="text-ink-muted">Overall Return</span>
              <span
                className={cn(
                  "num-mono font-semibold",
                  toNum(summary?.net_return_pct) >= 0
                    ? "text-emerald-600 dark:text-emerald-400"
                    : "text-rose-600 dark:text-rose-400"
                )}
              >
                {formatPct(summary?.net_return_pct)}
              </span>
            </div>
          </div>

          <div className="panel card-hover p-4">
            <div className="text-xs font-medium text-ink-muted">
              Available Cash / Holdings Value
            </div>
            <div className="mt-1.5 num-mono text-2xl font-bold tracking-tight text-ink-primary">
              {formatINR(summary?.cash_balance)}
            </div>
            <div className="mt-1 flex items-center justify-between text-xs">
              <span className="text-ink-muted">Invested Market Value</span>
              <span className="num-mono text-ink-secondary">
                {formatINR(summary?.market_value)}
              </span>
            </div>
          </div>

          <div className="panel card-hover p-4">
            <div className="flex items-center text-xs font-medium text-ink-muted">
              Total P&amp;L (Net of Fees) <ExplainBadge topic="realized_unrealized" />
            </div>
            <div
              className={cn(
                "mt-1.5 num-mono text-2xl font-bold tracking-tight",
                totalPnl >= 0
                  ? "text-emerald-600 dark:text-emerald-400"
                  : "text-rose-600 dark:text-rose-400"
              )}
            >
              {formatSignedINR(totalPnl)}
            </div>
            <div className="mt-1 flex items-center justify-between text-xs num-mono">
              <span className="text-ink-muted">
                Realized: {formatSignedINR(summary?.realized_pnl)}
              </span>
              <span className="text-ink-muted">
                Today: {formatSignedINR(summary?.today_realized_pnl)}
              </span>
            </div>
          </div>

          <div className="panel card-hover p-4">
            <div className="text-[11px] font-medium text-ink-muted">
              Win Rate &amp; Statutory Fees
            </div>
            <div className="mt-1.5 num-mono text-xl font-bold text-ink-primary">
              {analytics ? `${toNum(analytics.metrics.win_rate_pct).toFixed(1)}%` : "0.0%"}
            </div>
            <div className="mt-1 flex items-center justify-between text-[11px] num-mono">
              <span className="text-ink-muted">
                {analytics?.metrics.total_trades ?? 0} Closed
              </span>
              <span className="text-amber-400">
                Fees {formatINR(summary?.total_fees_paid)}
              </span>
            </div>
          </div>
        </div>

        {/* Equity Curve & Watchlist / Movers Preview */}
        <div
          {...dragBind("equity_curve")}
          style={{ order: sectionOrder("equity_curve") }}
          className={cn(
            "group grid grid-cols-1 gap-4 lg:grid-cols-12 rounded-lg transition",
            overSection === "equity_curve" && "ring-2 ring-brand p-1",
            dragSection === "equity_curve" && "opacity-60"
          )}
        >
          <div className="panel p-4 lg:col-span-8">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="flex items-center text-xs font-bold uppercase tracking-wider text-ink-primary">
                  <span
                    title="Drag section to rearrange"
                    className="w-0 overflow-hidden cursor-grab text-ink-muted opacity-0 transition-all group-hover:mr-1.5 group-hover:w-3.5 group-hover:opacity-80"
                  >
                    <GripVertical className="h-3.5 w-3.5" />
                  </span>
                  Virtual Equity Curve (INR)
                </h2>
                <p className="text-[11px] text-ink-muted">
                  Mark-to-market portfolio curve across completed executions &amp; open holdings
                </p>
              </div>
              <div className="flex items-center gap-3">
                <Link href="/portfolio" className="text-[11px] font-medium text-brand hover:underline">
                  Portfolio Details →
                </Link>
                <Link href="/analytics" className="text-[11px] font-medium text-brand hover:underline">
                  Full Quant Analytics →
                </Link>
              </div>
            </div>
            <EquityCurveChart
              points={analytics?.equity_curve ?? []}
              primaryLabel="Portfolio Equity"
              height={240}
            />
          </div>

          {/* Watchlist Preview */}
          <div className="panel p-4 lg:col-span-4">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-ink-primary">
                <Star className="h-3.5 w-3.5 text-amber-400" />
                Watchlist Pulse
              </h2>
              <Link href="/watchlist" className="text-[11px] text-brand hover:underline">
                Manage →
              </Link>
            </div>
            {topWatchlistItems.length === 0 ? (
              <div className="rounded border border-dashed border-subtle p-4 text-center text-xs text-ink-muted">
                No stocks in your watchlist yet.{" "}
                <Link href="/watchlist" className="text-brand underline">
                  Add symbols
                </Link>{" "}
                to track live moves.
              </div>
            ) : (
              <div className="space-y-1.5">
                {topWatchlistItems.map((it) => (
                  <Link
                    key={`${it.symbol}-${it.id}`}
                    href={`/desk?symbol=${encodeURIComponent(it.symbol)}&exchange=${it.exchange}`}
                    className="flex items-center justify-between rounded-md border border-subtle bg-elevated/50 px-2.5 py-2 text-xs hover:border-brand/50"
                  >
                    <div className="min-w-0">
                      <div className="font-mono font-bold text-ink-primary">{it.symbol}</div>
                      <div className="truncate text-[10px] text-ink-muted">
                        {it.company_name || it.sector}
                      </div>
                    </div>
                    <div className="text-right num-mono">
                      <div className="font-semibold text-ink-primary">
                        {it.last_price ? formatINR(it.last_price) : "—"}
                      </div>
                      {it.change_pct !== null && it.change_pct !== undefined && (
                        <div
                          className={cn(
                            "text-[10px] font-semibold",
                            toNum(it.change_pct) >= 0
                              ? "text-emerald-600 dark:text-emerald-400"
                              : "text-rose-600 dark:text-rose-400"
                          )}
                        >
                          {formatPct(it.change_pct)}
                        </div>
                      )}
                    </div>
                  </Link>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Open Positional Holdings Table */}
        <div
          {...dragBind("positions")}
          style={{ order: sectionOrder("positions") }}
          className={cn(
            "group panel p-4 rounded-lg transition",
            overSection === "positions" && "ring-2 ring-brand",
            dragSection === "positions" && "opacity-60"
          )}
        >
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="flex items-center text-xs font-bold uppercase tracking-wider text-ink-primary">
                <span
                  title="Drag section to rearrange"
                  className="w-0 overflow-hidden cursor-grab text-ink-muted opacity-0 transition-all group-hover:mr-1.5 group-hover:w-3.5 group-hover:opacity-80"
                >
                  <GripVertical className="h-3.5 w-3.5" />
                </span>
                Open Positional Holdings ({positions.length})
              </h2>
              <p className="text-[11px] text-ink-muted">
                Held duration, intended target horizon, live mark-to-market, and 1-click exit
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <Link href="/holdings" className="text-[11px] font-medium text-brand hover:underline">
                My Holdings →
              </Link>
              <Link href="/chart" className="text-[11px] font-medium text-brand hover:underline">
                Charts →
              </Link>
              <Link href="/portfolio" className="text-[11px] font-medium text-brand hover:underline">
                Investment Thesis Tracker →
              </Link>
              <Link href="/desk" className="text-[11px] font-medium text-brand hover:underline">
                + New Position
              </Link>
            </div>
          </div>

          {positions.length === 0 ? (
            <div className="rounded-lg border border-dashed border-subtle p-6 text-center text-xs text-ink-muted">
              No open holdings. Open the{" "}
              <Link href="/desk" className="font-semibold text-brand hover:underline">
                Trade Terminal
              </Link>{" "}
              to build your first positional equity holding.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[780px] text-left text-xs">
                <thead>
                  <tr className="border-b border-subtle text-[10px] uppercase tracking-wider text-ink-muted">
                    <th className="py-2 pr-3">Symbol</th>
                    <th className="py-2 px-2">Duration &amp; Goal</th>
                    <th className="py-2 px-2 text-right">Qty</th>
                    <th className="py-2 px-2 text-right">Avg Entry</th>
                    <th className="py-2 px-2 text-right">CMP</th>
                    <th className="py-2 px-2 text-right">Unrealized P&amp;L</th>
                    <th className="py-2 px-2 text-right">Feed</th>
                    <th className="py-2 pl-2 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-subtle/70">
                  {positions.map((pos) => {
                    const unrl = toNum(pos.unrealized_pnl);
                    const dur = formatHoldingDuration(
                      pos.days_held,
                      pos.intended_holding_months
                    );
                    return (
                      <tr key={pos.id} className="hover:bg-elevated/50">
                        <td className="py-2.5 pr-3">
                          <Link
                            href={`/desk?symbol=${pos.symbol}&exchange=${pos.exchange}`}
                            className="font-mono font-semibold text-brand hover:underline"
                          >
                            {pos.symbol}
                          </Link>
                          <div className="text-[10px] text-ink-muted">
                            {pos.sector} · <SegmentBadge segment={pos.segment} />
                          </div>
                        </td>
                        <td className="py-2.5 px-2">
                          <div className="flex items-center gap-1 text-[11px] font-medium text-ink-primary">
                            <Clock className="h-3 w-3 text-brand" />
                            {dur.heldLabel}
                          </div>
                          {dur.targetLabel && (
                            <div className="mt-1 w-28">
                              <div className="h-1 w-full rounded-full bg-elevated">
                                <div
                                  className="h-1 rounded-full bg-brand"
                                  style={{ width: `${dur.progressPct}%` }}
                                />
                              </div>
                              <div className="text-[9px] text-ink-muted">{dur.statusText}</div>
                            </div>
                          )}
                        </td>
                        <td className="py-2.5 px-2 text-right num-mono">
                          {toNum(pos.quantity)}
                        </td>
                        <td className="py-2.5 px-2 text-right num-mono text-ink-secondary">
                          {formatINR(pos.avg_entry_price)}
                        </td>
                        <td className="py-2.5 px-2 text-right num-mono font-medium text-ink-primary">
                          {formatINR(pos.current_price)}
                        </td>
                        <td
                          className={cn(
                            "py-2.5 px-2 text-right num-mono font-semibold",
                            unrl >= 0
                              ? "text-emerald-600 dark:text-emerald-400"
                              : "text-rose-600 dark:text-rose-400"
                          )}
                        >
                          {formatSignedINR(pos.unrealized_pnl)}
                          <div className="text-[10px] font-normal">
                            {formatPct(pos.unrealized_pct)}
                          </div>
                        </td>
                        <td className="py-2.5 px-2 text-right">
                          <FreshnessBadge tier={pos.data_freshness} source={pos.data_source} compact />
                        </td>
                        <td className="py-2.5 pl-2 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            <Link
                              href={`/desk?symbol=${pos.symbol}&side=SELL`}
                              className="rounded-lg border border-subtle bg-elevated px-2 py-1 text-[10px] text-ink-primary hover:border-brand/50"
                            >
                              Sell Partial
                            </Link>
                            <button
                              type="button"
                              disabled={closingPositionId === pos.id}
                              onClick={() => void handleQuickClosePosition(pos)}
                              className="rounded-lg border border-rose-200/80 bg-rose-50 px-2 py-1 text-[10px] font-medium text-rose-700 hover:bg-rose-100 dark:border-rose-800/70 dark:bg-rose-950/60 dark:text-rose-300 dark:hover:bg-rose-900/60 disabled:opacity-50"
                            >
                              {closingPositionId === pos.id ? "..." : "Exit All"}
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Orders + Recent Journal & Ledger */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12" style={{ order: sectionOrder("orders") }}>
          <div
            {...dragBind("orders")}
            className={cn(
              "group panel p-4 lg:col-span-7 rounded-lg transition",
              overSection === "orders" && "ring-2 ring-brand",
              dragSection === "orders" && "opacity-60"
            )}
          >
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <h2 className="flex items-center text-xs font-bold uppercase tracking-wider text-ink-primary">
                  <span
                    title="Drag section to rearrange"
                    className="w-0 overflow-hidden cursor-grab text-ink-muted opacity-0 transition-all group-hover:mr-1.5 group-hover:w-3.5 group-hover:opacity-80"
                  >
                    <GripVertical className="h-3.5 w-3.5" />
                  </span>
                  Order Book &amp; Execution Log
                </h2>
                <div className="inline-flex rounded border border-subtle bg-elevated p-0.5 text-[10px]">
                  <button
                    type="button"
                    onClick={() => setOrdersTab("RESTING")}
                    className={cn(
                      "rounded px-2 py-0.5 font-medium",
                      ordersTab === "RESTING" ? "bg-brand text-slate-950" : "text-ink-secondary"
                    )}
                  >
                    Resting ({restingOrders.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setOrdersTab("ALL")}
                    className={cn(
                      "rounded px-2 py-0.5 font-medium",
                      ordersTab === "ALL" ? "bg-brand text-slate-950" : "text-ink-secondary"
                    )}
                  >
                    Recent ({orders.length})
                  </button>
                </div>
              </div>

              <div className="flex items-center gap-2">
                {restingOrders.length > 0 && (
                  <button
                    type="button"
                    disabled={processingResting}
                    onClick={() => void handleProcessResting()}
                    className="inline-flex items-center gap-1 rounded border border-brand/40 bg-brand/10 px-2.5 py-1 text-[11px] font-medium text-brand hover:bg-brand/20"
                  >
                    <Play className="h-3 w-3" />
                    {processingResting ? "Checking..." : "Trigger Check"}
                  </button>
                )}
                <Link href="/history" className="inline-flex items-center gap-1 text-[11px] text-brand hover:underline">
                  <History className="h-3 w-3" />
                  All History →
                </Link>
              </div>
            </div>

            {shownOrders.length === 0 ? (
              <div className="rounded border border-dashed border-subtle p-5 text-center text-xs text-ink-muted">
                {ordersTab === "RESTING"
                  ? "No OPEN resting LIMIT / STOP / STOP_LIMIT orders."
                  : "No paper orders placed in this portfolio yet."}
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[540px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-subtle text-[10px] uppercase tracking-wider text-ink-muted">
                      <th className="py-1.5 pr-2">Time (IST)</th>
                      <th className="py-1.5 px-2">Symbol</th>
                      <th className="py-1.5 px-2">Side / Type</th>
                      <th className="py-1.5 px-2 text-right">Fill Qty</th>
                      <th className="py-1.5 px-2">Status</th>
                      <th className="py-1.5 pl-2 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-subtle/60">
                    {shownOrders.map((o: OrderRecord) => (
                      <tr key={o.id} className="hover:bg-elevated/40">
                        <td className="py-2 pr-2 text-[11px] text-ink-muted">
                          {formatDateTimeIST(o.created_at)}
                        </td>
                        <td className="py-2 px-2 font-mono font-semibold text-ink-primary">
                          {o.symbol}
                        </td>
                        <td className="py-2 px-2">
                          <div className="flex items-center gap-1.5">
                            <SideBadge side={o.side} />
                            <span className="text-[10px] text-ink-muted">
                              {o.order_type}
                            </span>
                          </div>
                        </td>
                        <td className="py-2 px-2 text-right num-mono">
                          {toNum(o.filled_quantity)} / {toNum(o.quantity)}
                        </td>
                        <td className="py-2 px-2">
                          <OrderStatusBadge status={o.status} />
                        </td>
                        <td className="py-2 pl-2 text-right">
                          {(o.status === "OPEN" || o.status === "PARTIAL") && (
                            <button
                              type="button"
                              disabled={busyOrderId === o.id}
                              onClick={() => void handleCancelOrder(o.id)}
                              className="rounded-lg border border-subtle px-2 py-0.5 text-[10px] text-rose-600 hover:border-rose-400 dark:text-rose-400"
                            >
                              Cancel
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div
            {...dragBind("journal")}
            style={{ order: sectionOrder("journal") }}
            className={cn(
              "group panel p-4 lg:col-span-5 space-y-4 rounded-lg transition",
              overSection === "journal" && "ring-2 ring-brand",
              dragSection === "journal" && "opacity-60"
            )}
          >
            <div>
              <div className="mb-2 flex items-center justify-between">
                <h2 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-ink-primary">
                  <BookOpen className="h-3.5 w-3.5 text-brand" />
                  Recent Trade Reflections
                </h2>
                <Link href="/journal" className="text-[11px] text-brand hover:underline">
                  Calendar &amp; Journal →
                </Link>
              </div>
              {journals.length === 0 ? (
                <p className="text-xs text-ink-muted">
                  Attach a thesis on any BUY or SELL order in Trade Terminal to build your decision archive.
                </p>
              ) : (
                <div className="space-y-2">
                  {journals.slice(0, 3).map((je) => (
                    <div
                      key={je.id}
                      className="rounded-md border border-subtle bg-elevated/60 p-2.5 text-xs"
                    >
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-1.5">
                          <SideBadge side={je.side} />
                          <span className="font-mono font-semibold text-ink-primary">
                            {je.symbol}
                          </span>
                          <span className="rounded bg-canvas px-1.5 py-0.5 text-[10px] text-ink-muted">
                            {je.emotional_state}
                          </span>
                        </div>
                        {je.realized_net_pnl !== null && je.realized_net_pnl !== undefined && (
                          <span
                            className={cn(
                              "num-mono font-semibold",
                              toNum(je.realized_net_pnl) >= 0
                                ? "text-emerald-600 dark:text-emerald-400"
                                : "text-rose-600 dark:text-rose-400"
                            )}
                          >
                            {formatSignedINR(je.realized_net_pnl)}
                          </span>
                        )}
                      </div>
                      <p className="mt-1 line-clamp-2 text-[11px] text-ink-secondary">
                        {je.thesis || je.entry_reason || je.exit_reflection || "No note recorded."}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="border-t border-subtle pt-3">
              <div className="mb-2 flex items-center justify-between">
                <h3 className="text-xs font-bold uppercase tracking-wider text-ink-primary">
                  Virtual Cash Ledger
                </h3>
                <span className="text-[10px] text-ink-muted">
                  Last {Math.min(5, workspace?.ledger.length ?? 0)}
                </span>
              </div>
              <div className="space-y-1.5 text-[11px]">
                {(workspace?.ledger ?? []).slice(0, 5).map((item) => {
                  const credit =
                    item.entry_type === "INITIAL" ||
                    item.entry_type === "DEPOSIT" ||
                    item.entry_type === "TRADE_CREDIT" ||
                    item.entry_type === "RESET";
                  return (
                    <div
                      key={item.id}
                      className="flex items-center justify-between rounded border border-subtle/60 bg-elevated/40 px-2.5 py-1.5"
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        {credit ? (
                          <ArrowDownLeft className="h-3.5 w-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" />
                        ) : (
                          <ArrowUpRight className="h-3.5 w-3.5 shrink-0 text-rose-600 dark:text-rose-400" />
                        )}
                        <div className="min-w-0">
                          <div className="truncate font-medium text-ink-primary">
                            {item.note || item.entry_type}
                          </div>
                          <div className="text-[10px] text-ink-muted">
                            {formatDateTimeIST(item.created_at)}
                          </div>
                        </div>
                      </div>
                      <div className="text-right num-mono shrink-0">
                        <div className={credit ? "font-semibold text-emerald-600 dark:text-emerald-400" : "font-semibold text-rose-600 dark:text-rose-400"}>
                          {credit ? "+" : "-"}
                          {formatINR(item.amount)}
                        </div>
                        <div className="text-[10px] text-ink-muted">
                          Bal: {formatINR(item.balance_after)}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Deposit / Withdraw Virtual Funds Modal */}
      {fundsModalOpen && (
        <div className="modal-backdrop fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="panel w-full max-w-sm p-5 shadow-2xl">
            <div className="mb-3 flex items-center justify-between border-b border-subtle pb-2.5">
              <h3 className="text-sm font-semibold text-ink-primary">
                Virtual Cash Ledger Adjustment
              </h3>
              <button
                type="button"
                onClick={() => setFundsModalOpen(false)}
                className="text-ink-muted hover:text-ink-primary"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={handleFundsSubmit} className="space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => setFundsType("DEPOSIT")}
                  className={cn(
                    "rounded-xl border py-1.5 font-semibold transition",
                    fundsType === "DEPOSIT"
                      ? "border-emerald-300 bg-emerald-50 text-emerald-700 dark:border-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300"
                      : "border-subtle bg-elevated text-ink-secondary"
                  )}
                >
                  DEPOSIT
                </button>
                <button
                  type="button"
                  onClick={() => setFundsType("WITHDRAW")}
                  className={cn(
                    "rounded-xl border py-1.5 font-semibold transition",
                    fundsType === "WITHDRAW"
                      ? "border-rose-300 bg-rose-50 text-rose-700 dark:border-rose-700 dark:bg-rose-950/60 dark:text-rose-300"
                      : "border-subtle bg-elevated text-ink-secondary"
                  )}
                >
                  WITHDRAW
                </button>
              </div>
              <div>
                <label className="mb-1 block text-ink-secondary">Amount (₹)</label>
                <input
                  type="number"
                  min="1"
                  step="100"
                  value={fundsAmount}
                  onChange={(e) => setFundsAmount(e.target.value)}
                  className="input-terminal num-mono w-full px-3 py-2"
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-ink-secondary">Note</label>
                <input
                  type="text"
                  value={fundsNote}
                  onChange={(e) => setFundsNote(e.target.value)}
                  className="input-terminal w-full px-3 py-2"
                  placeholder="Monthly SIP allocation"
                />
              </div>
              <div className="flex items-center gap-1.5 rounded bg-elevated p-2 text-[10px] text-ink-muted">
                <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-400" />
                <span>Immutable virtual ledger entry. Zero real money involved.</span>
              </div>
              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setFundsModalOpen(false)}
                  className="rounded border border-subtle px-3 py-1.5 text-ink-secondary"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={fundsBusy}
                  className="rounded bg-brand px-4 py-1.5 font-semibold text-slate-950 disabled:opacity-50"
                >
                  {fundsBusy ? "Saving..." : "Confirm"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
