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
  GripVertical,
  Play,
  Plus,
  RefreshCw,
  ShieldAlert,
  UserPlus,
  Wallet,
  X,
} from "lucide-react";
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
import { useWorkspace } from "@/context/WorkspaceContext";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import {
  formatDateTimeIST,
  formatINR,
  formatPct,
  formatSignedINR,
  generateIdempotencyKey,
  toNum,
} from "@/lib/format";
import { reorderItems } from "@/lib/workspacePrefs";
import type {
  JournalEntryRecord,
  OrderRecord,
  PortfolioAnalyticsResponse,
  PortfolioWorkspaceResponse,
  PositionView,
} from "@/types/api";

export default function CommandCenterPage() {
  const {
    activePortfolioId,
    activePortfolio,
    portfoliosLoading,
    createPortfolio,
    refreshPortfolios,
    preferences,
    updatePreferences,
    setAuthModalOpen,
  } = useWorkspace();

  const [dragSection, setDragSection] = useState<string | null>(null);
  const [overSection, setOverSection] = useState<string | null>(null);

  const [workspace, setWorkspace] = useState<PortfolioWorkspaceResponse | null>(null);
  const [analytics, setAnalytics] = useState<PortfolioAnalyticsResponse | null>(null);
  const [journals, setJournals] = useState<JournalEntryRecord[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<unknown>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [ordersTab, setOrdersTab] = useState<"RESTING" | "ALL">("RESTING");
  const [createModalOpen, setCreateModalOpen] = useState(false);

  // Funds modal
  const [fundsModalOpen, setFundsModalOpen] = useState(false);
  const [fundsType, setFundsType] = useState<"DEPOSIT" | "WITHDRAW">("DEPOSIT");
  const [fundsAmount, setFundsAmount] = useState("25000");
  const [fundsNote, setFundsNote] = useState("Virtual SIP Top-up");
  const [fundsBusy, setFundsBusy] = useState(false);
  const [busyOrderId, setBusyOrderId] = useState<string | null>(null);
  const [closingPositionId, setClosingPositionId] = useState<string | null>(null);
  const [processingResting, setProcessingResting] = useState(false);

  const loadDashboard = useCallback(async () => {
    if (!activePortfolioId) {
      setWorkspace(null);
      setAnalytics(null);
      setJournals([]);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [ws, an, jn] = await Promise.all([
        quantApi.getPortfolioSummary(activePortfolioId),
        quantApi.getAnalytics(activePortfolioId).catch(() => null),
        quantApi
          .listJournalEntries({ portfolio_id: activePortfolioId })
          .catch(() => [] as JournalEntryRecord[]),
      ]);
      setWorkspace(ws);
      setAnalytics(an);
      setJournals(jn);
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
        name: "NSE Core Virtual Book",
        market: "NSE",
        initial_capital: 100000,
        charge_profile: "NSE_CNC",
        max_trade_risk_pct: 1.0,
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
      setActionMsg("Evaluated resting LIMIT / STOP orders against latest market bars.");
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
        thesis: "Quick market exit from Command Center holdings table.",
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
            <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-xl bg-brand/15 font-mono text-sm font-extrabold text-brand ring-1 ring-brand/40">
              VT
            </div>
            <h1 className="text-xl font-bold tracking-tight text-ink-primary">
              Welcome to Vijay TradeLab
            </h1>
            <p className="mx-auto mt-2 max-w-xl text-xs leading-relaxed text-ink-secondary">
              Launch a ₹1,00,000 virtual NSE portfolio engineered for disciplined execution,
              granular Indian statutory charge tracking, behavioral trade journaling, and
              look-ahead-free historical strategy backtesting.
            </p>
            <div className="mt-5 flex flex-wrap items-center justify-center gap-3">
              <button
                type="button"
                onClick={handleQuickDefaultPortfolio}
                className="inline-flex items-center gap-1.5 rounded-md bg-brand px-4 py-2 text-xs font-semibold text-slate-950 shadow-sm hover:opacity-90"
              >
                <Plus className="h-4 w-4" />
                Launch ₹1,00,000 NSE Portfolio
              </button>
              <button
                type="button"
                onClick={() => setCreateModalOpen(true)}
                className="rounded-md border border-subtle bg-elevated px-4 py-2 text-xs font-medium text-ink-primary hover:border-brand/50"
              >
                Customize Capital & Risk Rules
              </button>
              <button
                type="button"
                onClick={() => setAuthModalOpen(true)}
                className="inline-flex items-center gap-1.5 rounded-md border border-brand/40 bg-brand/10 px-4 py-2 text-xs font-medium text-brand hover:bg-brand/20"
              >
                <UserPlus className="h-3.5 w-3.5" />
                Switch / Create Account
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 divide-y divide-subtle bg-surface/60 text-left text-xs md:grid-cols-3 md:divide-x md:divide-y-0">
            <div className="p-4">
              <div className="font-semibold text-ink-primary">
                1. Realistic NSE Execution
              </div>
              <p className="mt-1 text-[11px] leading-relaxed text-ink-muted">
                CNC & MIS fees, STT, stamp duty, GST, slippage modeling, and idempotent
                limit/stop simulation.
              </p>
            </div>
            <div className="p-4">
              <div className="font-semibold text-ink-primary">
                2. Disciplined Trade Journal
              </div>
              <p className="mt-1 text-[11px] leading-relaxed text-ink-muted">
                Capture setup thesis, conviction, emotional state, R-multiples, and mistake
                cost analytics on every fill.
              </p>
            </div>
            <div className="p-4">
              <div className="font-semibold text-ink-primary">
                3. Quantitative Research Lab
              </div>
              <p className="mt-1 text-[11px] leading-relaxed text-ink-muted">
                Test 100–200+ trades sequentially with zero look-ahead bias, out-of-sample
                splits, Sharpe & Max Drawdown.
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
  const allOrders: OrderRecord[] = workspace?.orders ?? [];
  const restingOrders = allOrders.filter(
    (o) => o.status === "OPEN" || o.status === "PARTIAL"
  );
  const displayedOrders = ordersTab === "RESTING" ? restingOrders : allOrders;
  const ledger = workspace?.ledger ?? [];
  const riskWarnings = workspace?.risk_warnings ?? [];

  const equityVal = toNum(summary?.net_equity);
  const todayPnl = toNum(summary?.today_realized_pnl);
  const dailyLossCapInr =
    equityVal > 0
      ? (equityVal * toNum(summary?.daily_loss_limit_pct, 3)) / 100
      : 0;
  const lossUsedPct =
    todayPnl < 0 && dailyLossCapInr > 0
      ? Math.min(100, (Math.abs(todayPnl) / dailyLossCapInr) * 100)
      : 0;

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
            Command Center {summary ? `· ${summary.name}` : ""}
          </h1>
          <p className="text-[11px] text-ink-muted">
            Portfolio valuation, resting order execution, risk guards & virtual funds ledger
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
            Deposit / Withdraw Cash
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
            Open Trade Desk
          </Link>
        </div>
      </div>

      <ErrorBanner error={error} onRetry={loadDashboard} />

      {actionMsg && (
        <div className="flex items-center justify-between rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4" />
            {actionMsg}
          </span>
          <button
            type="button"
            onClick={() => setActionMsg(null)}
            className="text-emerald-300 hover:text-white"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Risk Warnings & Daily Loss Guard Alert */}
      {(summary?.daily_loss_breached || riskWarnings.length > 0) && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs">
          <div className="flex items-center gap-2 font-semibold text-amber-300">
            <ShieldAlert className="h-4 w-4" />
            <span>
              {summary?.daily_loss_breached
                ? "DAILY LOSS GUARD BREACHED — Pause new risk and review open positions."
                : "Risk Engine Telemetry Alerts"}
            </span>
          </div>
          {riskWarnings.length > 0 && (
            <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-ink-secondary">
              {riskWarnings.map((w, idx) => (
                <li key={idx}>{w}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* Draggable Overview Workspace Grid (per-user saved order) */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
      {/* 5 Institutional KPI Cards */}
      <section
        {...dragBind("kpis")}
        style={{ order: sectionOrder("kpis") }}
        className={cn(
          "group xl:col-span-12 rounded-lg transition",
          overSection === "kpis" && "ring-2 ring-brand",
          dragSection === "kpis" && "opacity-60"
        )}
      >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <div className="panel border-t-2 border-t-brand/70 p-3.5 transition-colors hover:border-brand/40">
          <div className="flex items-center justify-between text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            <span>Net Equity</span>
            <GripVertical className="h-3 w-3 cursor-grab opacity-0 transition-opacity group-hover:opacity-60 active:cursor-grabbing" />
          </div>
          <div className="num-mono mt-1.5 text-xl font-bold tracking-tight text-ink-primary">
            {formatINR(summary?.net_equity)}
          </div>
          <div
            className={cn(
              "num-mono mt-1.5 text-[11px] font-semibold",
              toNum(summary?.net_return_pct) >= 0 ? "text-emerald-400" : "text-rose-400"
            )}
          >
            {formatPct(summary?.net_return_pct)} vs Capital
          </div>
        </div>

        <div className="panel border-t-2 border-t-sky-500/45 p-3.5 transition-colors hover:border-brand/40">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            Free Cash
          </div>
          <div className="num-mono mt-1.5 text-xl font-bold tracking-tight text-ink-primary">
            {formatINR(summary?.cash_balance)}
          </div>
          <div className="num-mono mt-1.5 text-[11px] text-ink-secondary">
            Invested: {formatINR(summary?.invested_cost)}
          </div>
        </div>

        <div className="panel border-t-2 border-t-emerald-500/45 p-3.5 transition-colors hover:border-brand/40">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            Unrealized P&L
          </div>
          <div
            className={cn(
              "num-mono mt-1.5 text-xl font-bold tracking-tight",
              toNum(summary?.unrealized_pnl) >= 0 ? "text-emerald-400" : "text-rose-400"
            )}
          >
            {formatSignedINR(summary?.unrealized_pnl)}
          </div>
          <div className="num-mono mt-1.5 text-[11px] text-ink-secondary">
            Mkt Value: {formatINR(summary?.market_value)}
          </div>
        </div>

        <div className="panel border-t-2 border-t-indigo-500/45 p-3.5 transition-colors hover:border-brand/40">
          <div className="flex items-center text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            Realized P&L
            <ExplainBadge topic="stt" />
          </div>
          <div
            className={cn(
              "num-mono mt-1.5 text-xl font-bold tracking-tight",
              toNum(summary?.realized_pnl) >= 0 ? "text-emerald-400" : "text-rose-400"
            )}
          >
            {formatSignedINR(summary?.realized_pnl)}
          </div>
          <div className="num-mono mt-1.5 text-[11px] text-ink-secondary">
            Statutory Fees: {formatINR(summary?.total_fees_paid)}
          </div>
        </div>

        <div className="panel border-t-2 border-t-amber-500/55 p-3.5 transition-colors hover:border-brand/40">
          <div className="flex items-center text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            Today&apos;s Risk Guard
            <ExplainBadge topic="daily_loss_guard" />
          </div>
          <div
            className={cn(
              "num-mono mt-1.5 text-xl font-bold tracking-tight",
              todayPnl >= 0 ? "text-emerald-400" : "text-rose-400"
            )}
          >
            {formatSignedINR(todayPnl)}
          </div>
          <div className="mt-1.5">
            <div className="flex justify-between text-[10px] text-ink-muted">
              <span>Cap: -{toNum(summary?.daily_loss_limit_pct, 3).toFixed(1)}%</span>
              <span className="num-mono">{lossUsedPct.toFixed(0)}% used</span>
            </div>
            <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-elevated">
              <div
                className={cn(
                  "h-full rounded-full transition-all",
                  lossUsedPct >= 80
                    ? "bg-rose-500"
                    : lossUsedPct >= 40
                      ? "bg-amber-400"
                      : "bg-emerald-500"
                )}
                style={{ width: `${Math.max(4, lossUsedPct)}%` }}
              />
            </div>
          </div>
        </div>
      </div>
      </section>

      {/* Equity Curve */}
        <div
          {...dragBind("equity_curve")}
          style={{ order: sectionOrder("equity_curve") }}
          className={cn(
            "group panel p-3.5 xl:col-span-5 transition",
            overSection === "equity_curve" && "ring-2 ring-brand",
            dragSection === "equity_curve" && "opacity-60"
          )}
        >
          <div className="mb-2.5 flex items-center justify-between">
            <div>
              <h2 className="flex items-center text-xs font-semibold uppercase tracking-wider text-ink-secondary">
                <GripVertical className="h-3.5 w-0 overflow-hidden cursor-grab text-ink-muted opacity-0 transition-all group-hover:mr-1.5 group-hover:w-3.5 group-hover:opacity-80 active:cursor-grabbing" />
                Portfolio Equity Curve
              </h2>
              <p className="text-[11px] text-ink-muted">
                Net equity progression including NSE fees & slippage
              </p>
            </div>
            <Link href="/analytics" className="text-[11px] text-brand hover:underline">
              Full Analytics →
            </Link>
          </div>
          <EquityCurveChart
            points={analytics?.equity_curve ?? []}
            primaryLabel={summary?.name ?? "Portfolio"}
            height={235}
          />
        </div>

        {/* Active Holdings Table */}
        <div
          {...dragBind("positions")}
          style={{ order: sectionOrder("positions") }}
          className={cn(
            "group panel p-3.5 xl:col-span-7 transition",
            overSection === "positions" && "ring-2 ring-brand",
            dragSection === "positions" && "opacity-60"
          )}
        >
          <div className="mb-2.5 flex items-center justify-between">
            <div>
              <h2 className="flex items-center text-xs font-semibold uppercase tracking-wider text-ink-secondary">
                <GripVertical className="h-3.5 w-0 overflow-hidden cursor-grab text-ink-muted opacity-0 transition-all group-hover:mr-1.5 group-hover:w-3.5 group-hover:opacity-80 active:cursor-grabbing" />
                Active Positions ({positions.length})
              </h2>
              <p className="text-[11px] text-ink-muted">
                Mark-to-market live/delayed valuation with quick exit
              </p>
            </div>
            <Link href="/desk" className="text-[11px] text-brand hover:underline">
              + New Position
            </Link>
          </div>

          {positions.length === 0 ? (
            <div className="flex h-48 flex-col items-center justify-center rounded-lg border border-dashed border-subtle text-center text-xs text-ink-muted">
              <p>No active holdings in this portfolio.</p>
              <Link
                href="/desk"
                className="mt-2 rounded bg-brand/15 px-3 py-1 text-brand hover:bg-brand/25"
              >
                Place your first paper order →
              </Link>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-subtle text-[10px] uppercase tracking-wider text-ink-muted">
                    <th className="py-2 pr-2">Symbol</th>
                    <th className="py-2 px-2">Seg</th>
                    <th className="py-2 px-2 text-right">Qty</th>
                    <th className="py-2 px-2 text-right">Avg</th>
                    <th className="py-2 px-2 text-right">LTP / Feed</th>
                    <th className="py-2 px-2 text-right">Unrealized P&L</th>
                    <th className="py-2 pl-2 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-subtle/60">
                  {positions.map((pos) => {
                    const pnl = toNum(pos.unrealized_pnl);
                    return (
                      <tr key={pos.id} className="hover:bg-elevated/40">
                        <td className="py-2 pr-2">
                          <Link
                            href={`/desk?symbol=${encodeURIComponent(pos.symbol)}&exchange=${pos.exchange}`}
                            className="font-semibold text-ink-primary hover:text-brand"
                          >
                            {pos.symbol}
                          </Link>
                          <div className="text-[10px] text-ink-muted">{pos.sector}</div>
                        </td>
                        <td className="py-2 px-2">
                          <SegmentBadge segment={pos.segment} />
                        </td>
                        <td className="num-mono py-2 px-2 text-right">
                          {toNum(pos.quantity)}
                        </td>
                        <td className="num-mono py-2 px-2 text-right">
                          {formatINR(pos.avg_entry_price)}
                        </td>
                        <td className="py-2 px-2 text-right">
                          <div className="num-mono font-medium">
                            {formatINR(pos.current_price)}
                          </div>
                          <div className="mt-0.5 flex justify-end">
                            <FreshnessBadge tier={pos.data_freshness} compact />
                          </div>
                        </td>
                        <td className="num-mono py-2 px-2 text-right">
                          <div
                            className={cn(
                              "font-semibold",
                              pnl >= 0 ? "text-emerald-400" : "text-rose-400"
                            )}
                          >
                            {formatSignedINR(pnl)}
                          </div>
                          <div
                            className={cn(
                              "text-[10px]",
                              pnl >= 0 ? "text-emerald-400/80" : "text-rose-400/80"
                            )}
                          >
                            {formatPct(pos.unrealized_pct)}
                          </div>
                        </td>
                        <td className="py-2 pl-2 text-right">
                          <button
                            type="button"
                            onClick={() => void handleQuickClosePosition(pos)}
                            disabled={closingPositionId === pos.id}
                            className="rounded border border-rose-500/40 bg-rose-500/10 px-2 py-1 text-[10px] font-semibold text-rose-400 hover:bg-rose-500/20 disabled:opacity-50"
                          >
                            {closingPositionId === pos.id ? "Closing..." : "Exit Mkt"}
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

      {/* Resting & Recent Orders */}
      <div
        {...dragBind("orders")}
        style={{ order: sectionOrder("orders") }}
        className={cn(
          "group panel p-3.5 xl:col-span-12 transition",
          overSection === "orders" && "ring-2 ring-brand",
          dragSection === "orders" && "opacity-60"
        )}
      >
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-3">
            <h2 className="flex items-center text-xs font-semibold uppercase tracking-wider text-ink-secondary">
              <GripVertical className="h-3.5 w-0 overflow-hidden cursor-grab text-ink-muted opacity-0 transition-all group-hover:mr-1.5 group-hover:w-3.5 group-hover:opacity-80 active:cursor-grabbing" />
              Order Book
            </h2>
            <div className="inline-flex rounded border border-subtle bg-elevated p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setOrdersTab("RESTING")}
                className={cn(
                  "rounded px-2.5 py-0.5 font-medium transition",
                  ordersTab === "RESTING"
                    ? "bg-brand text-slate-950"
                    : "text-ink-secondary hover:text-ink-primary"
                )}
              >
                Resting ({restingOrders.length})
              </button>
              <button
                type="button"
                onClick={() => setOrdersTab("ALL")}
                className={cn(
                  "rounded px-2.5 py-0.5 font-medium transition",
                  ordersTab === "ALL"
                    ? "bg-brand text-slate-950"
                    : "text-ink-secondary hover:text-ink-primary"
                )}
              >
                All ({allOrders.length})
              </button>
            </div>
          </div>

          <button
            type="button"
            onClick={() => void handleProcessResting()}
            disabled={processingResting}
            className="inline-flex items-center gap-1.5 rounded border border-brand/40 bg-brand/10 px-2.5 py-1 text-[11px] font-semibold text-brand hover:bg-brand/20 disabled:opacity-50"
          >
            <Play className="h-3 w-3" />
            {processingResting ? "Evaluating..." : "Process Resting LIMIT / STOP"}
          </button>
        </div>

        {displayedOrders.length === 0 ? (
          <div className="rounded-lg border border-dashed border-subtle py-6 text-center text-xs text-ink-muted">
            {ordersTab === "RESTING"
              ? "No resting OPEN or PARTIAL orders."
              : "No orders placed in this portfolio yet."}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-subtle text-[10px] uppercase tracking-wider text-ink-muted">
                  <th className="py-2 pr-2">Time (IST)</th>
                  <th className="py-2 px-2">Symbol</th>
                  <th className="py-2 px-2">Side / Type</th>
                  <th className="py-2 px-2 text-right">Fill / Qty</th>
                  <th className="py-2 px-2 text-right">Trigger / Limit</th>
                  <th className="py-2 px-2">Status</th>
                  <th className="py-2 px-2">Feed</th>
                  <th className="py-2 pl-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-subtle/60">
                {displayedOrders.slice(0, 20).map((ord) => {
                  const canCancel = ord.status === "OPEN" || ord.status === "PARTIAL";
                  return (
                    <tr key={ord.id} className="hover:bg-elevated/40">
                      <td className="py-2 pr-2 text-[11px] text-ink-muted">
                        {formatDateTimeIST(ord.created_at)}
                      </td>
                      <td className="py-2 px-2 font-semibold">
                        <Link
                          href={`/desk?symbol=${encodeURIComponent(ord.symbol)}`}
                          className="hover:text-brand"
                        >
                          {ord.symbol}
                        </Link>
                      </td>
                      <td className="py-2 px-2">
                        <div className="flex items-center gap-1.5">
                          <SideBadge side={ord.side} />
                          <span className="font-mono text-[10px] text-ink-secondary">
                            {ord.order_type} · {ord.segment}
                          </span>
                        </div>
                      </td>
                      <td className="num-mono py-2 px-2 text-right">
                        {toNum(ord.filled_quantity)} / {toNum(ord.quantity)}
                      </td>
                      <td className="num-mono py-2 px-2 text-right">
                        {ord.limit_price
                          ? formatINR(ord.limit_price)
                          : ord.stop_price
                            ? formatINR(ord.stop_price)
                            : "MKT"}
                      </td>
                      <td className="py-2 px-2">
                        <OrderStatusBadge status={ord.status} />
                      </td>
                      <td className="py-2 px-2">
                        <FreshnessBadge tier={ord.data_freshness} compact />
                      </td>
                      <td className="py-2 pl-2 text-right">
                        {canCancel ? (
                          <button
                            type="button"
                            onClick={() => void handleCancelOrder(ord.id)}
                            disabled={busyOrderId === ord.id}
                            className="rounded border border-subtle bg-elevated px-2 py-0.5 text-[10px] text-ink-secondary hover:border-rose-500/50 hover:text-rose-400"
                          >
                            {busyOrderId === ord.id ? "..." : "Cancel"}
                          </button>
                        ) : (
                          <span className="font-mono text-[10px] text-ink-muted">
                            #{ord.id.slice(0, 6)}
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Quick Journal Feed + Virtual Funds Ledger */}
      <div
        {...dragBind("journal")}
        style={{ order: sectionOrder("journal") }}
        className={cn(
          "group grid grid-cols-1 gap-4 xl:col-span-12 lg:grid-cols-2 rounded-lg transition",
          overSection === "journal" && "ring-2 ring-brand",
          dragSection === "journal" && "opacity-60"
        )}
      >
        <div className="panel p-3.5">
          <div className="mb-2.5 flex items-center justify-between">
            <h2 className="flex items-center text-xs font-semibold uppercase tracking-wider text-ink-secondary">
              <GripVertical className="h-3.5 w-0 overflow-hidden cursor-grab text-ink-muted opacity-0 transition-all group-hover:mr-1.5 group-hover:w-3.5 group-hover:opacity-80 active:cursor-grabbing" />
              <BookOpen className="mr-1.5 h-3.5 w-3.5 text-brand" />
              Recent Journal Feed
            </h2>
            <Link href="/journal" className="text-[11px] text-brand hover:underline">
              Open Journal →
            </Link>
          </div>
          {journals.length === 0 ? (
            <div className="py-6 text-center text-xs text-ink-muted">
              No journal notes yet. Attach your setup thesis directly on the Trade Desk.
            </div>
          ) : (
            <div className="space-y-2">
              {journals.slice(0, 5).map((entry) => (
                <div
                  key={entry.id}
                  className="rounded border border-subtle bg-elevated/50 p-2.5 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-ink-primary">
                        {entry.symbol}
                      </span>
                      <SideBadge side={entry.side} />
                      <span className="rounded bg-canvas px-1.5 py-0.5 text-[10px] text-ink-secondary">
                        {entry.emotional_state}
                      </span>
                    </div>
                    <span className="text-[10px] text-ink-muted">
                      {formatDateTimeIST(entry.created_at)}
                    </span>
                  </div>
                  <p className="mt-1 line-clamp-2 text-[11px] text-ink-secondary">
                    {entry.thesis || entry.exit_reflection || "No thesis note logged."}
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="panel p-3.5">
          <div className="mb-2.5 flex items-center justify-between">
            <h2 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-ink-secondary">
              <Wallet className="h-3.5 w-3.5 text-brand" />
              Virtual Funds Ledger
            </h2>
            <button
              type="button"
              onClick={() => setFundsModalOpen(true)}
              className="text-[11px] text-brand hover:underline"
            >
              + Adjust Cash
            </button>
          </div>
          {ledger.length === 0 ? (
            <div className="py-6 text-center text-xs text-ink-muted">
              No deposits or withdrawals recorded yet.
            </div>
          ) : (
            <div className="space-y-1.5">
              {ledger.slice(0, 6).map((item) => {
                const isDeposit = item.entry_type === "DEPOSIT";
                return (
                  <div
                    key={item.id}
                    className="flex items-center justify-between rounded border border-subtle bg-elevated/40 px-2.5 py-2 text-xs"
                  >
                    <div className="flex items-center gap-2">
                      {isDeposit ? (
                        <ArrowDownLeft className="h-3.5 w-3.5 text-emerald-400" />
                      ) : (
                        <ArrowUpRight className="h-3.5 w-3.5 text-rose-400" />
                      )}
                      <div>
                        <div className="font-medium text-ink-primary">
                          {item.entry_type}
                        </div>
                        <div className="text-[10px] text-ink-muted">
                          {item.note || formatDateTimeIST(item.created_at)}
                        </div>
                      </div>
                    </div>
                    <div className="text-right">
                      <div
                        className={cn(
                          "num-mono font-semibold",
                          isDeposit ? "text-emerald-400" : "text-rose-400"
                        )}
                      >
                        {isDeposit ? "+" : "-"}
                        {formatINR(item.amount)}
                      </div>
                      <div className="num-mono text-[10px] text-ink-muted">
                        Bal: {formatINR(item.balance_after)}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
      </div>

      {/* Deposit / Withdraw Virtual Funds Modal */}
      {fundsModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-sm">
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
                    "rounded border py-1.5 font-semibold",
                    fundsType === "DEPOSIT"
                      ? "border-emerald-500/60 bg-emerald-500/15 text-emerald-400"
                      : "border-subtle bg-elevated text-ink-secondary"
                  )}
                >
                  DEPOSIT
                </button>
                <button
                  type="button"
                  onClick={() => setFundsType("WITHDRAW")}
                  className={cn(
                    "rounded border py-1.5 font-semibold",
                    fundsType === "WITHDRAW"
                      ? "border-rose-500/60 bg-rose-500/15 text-rose-400"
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
                  placeholder="SIP monthly allocation"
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
