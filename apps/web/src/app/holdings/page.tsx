"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  CandlestickChart,
  CheckCircle2,
  Clock,
  Layers,
  LayoutGrid,
  LineChart,
  Plus,
  RefreshCw,
  Search,
  Table2,
  Target,
  TrendingDown,
  TrendingUp,
  X,
} from "lucide-react";
import { AddMoneyModal } from "@/components/AddMoneyModal";
import { ErrorBanner } from "@/components/ErrorBanner";
import { FreshnessBadge, SegmentBadge } from "@/components/FreshnessBadge";
import { PortfolioAnalyticsDonuts } from "@/components/PortfolioAnalyticsDonuts";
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
import type { PortfolioWorkspaceResponse, PositionView } from "@/types/api";

type ViewMode = "table" | "cards";

export default function MyHoldingsPage() {
  const { activePortfolioId, activePortfolio, refreshPortfolios } = useWorkspace();
  const [workspace, setWorkspace] = useState<PortfolioWorkspaceResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [addMoneyOpen, setAddMoneyOpen] = useState(false);
  const [closingId, setClosingId] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<ViewMode>("table");

  const [query, setQuery] = useState("");
  const [sectorFilter, setSectorFilter] = useState("ALL");
  const [pnlFilter, setPnlFilter] = useState<"ALL" | "GAIN" | "LOSS">("ALL");
  const [sortBy, setSortBy] = useState<
    "market_value" | "unrealized_pnl" | "unrealized_pct" | "days_held"
  >("market_value");

  const loadHoldings = useCallback(async () => {
    if (!activePortfolioId) {
      setWorkspace(null);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const ws = await quantApi.getPortfolioSummary(activePortfolioId);
      setWorkspace(ws);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [activePortfolioId]);

  useEffect(() => {
    void loadHoldings();
  }, [loadHoldings]);

  async function handleExitAll(pos: PositionView) {
    if (!activePortfolioId) return;
    const confirmed =
      typeof window === "undefined" ||
      window.confirm(
        `Sell all ${toNum(pos.quantity)} shares of ${pos.symbol} (${pos.segment}) at market price?`
      );
    if (!confirmed) return;
    setClosingId(pos.id);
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
        exit_reason: "Full exit from My Holdings section.",
      });
      setActionMsg(`Exited all ${toNum(pos.quantity)} shares of ${pos.symbol}.`);
      await Promise.all([loadHoldings(), refreshPortfolios()]);
    } catch (err) {
      setError(err);
    } finally {
      setClosingId(null);
    }
  }

  const summary = workspace?.summary ?? activePortfolio;
  const positions = useMemo(() => workspace?.positions ?? [], [workspace?.positions]);
  const recentOrders = useMemo(() => {
    const all = workspace?.orders ?? [];
    return [...all]
      .filter((o) =>
        ["OPEN", "PENDING", "TRIGGERED", "PARTIALLY_FILLED", "FILLED"].includes(
          String(o.status || "").toUpperCase()
        )
      )
      .sort(
        (a, b) =>
          new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
      )
      .slice(0, 10);
  }, [workspace?.orders]);
  const availableCash = toNum(
    summary?.available_cash,
    toNum(summary?.cash_balance) - toNum(summary?.reserved_cash)
  );

  const sectors = useMemo(
    () => Array.from(new Set(positions.map((p) => p.sector))).sort(),
    [positions]
  );

  const filteredPositions = useMemo(() => {
    const q = query.trim().toUpperCase();
    const list = positions.filter((pos) => {
      if (
        q &&
        !pos.symbol.includes(q) &&
        !(pos.company_name || "").toUpperCase().includes(q)
      ) {
        return false;
      }
      if (sectorFilter !== "ALL" && pos.sector !== sectorFilter) return false;
      const unrl = toNum(pos.unrealized_pnl);
      if (pnlFilter === "GAIN" && unrl < 0) return false;
      if (pnlFilter === "LOSS" && unrl >= 0) return false;
      return true;
    });
    return [...list].sort((a, b) => {
      if (sortBy === "days_held") {
        return (b.days_held ?? 0) - (a.days_held ?? 0);
      }
      return toNum(b[sortBy]) - toNum(a[sortBy]);
    });
  }, [positions, query, sectorFilter, pnlFilter, sortBy]);

  const { sectorAllocation, bestPos, worstPos } = useMemo(() => {
    const sectorMap = new Map<string, number>();
    let totalMv = 0;
    let best: PositionView | null = null;
    let worst: PositionView | null = null;

    for (const p of positions) {
      const mv = toNum(p.market_value);
      totalMv += mv;
      sectorMap.set(p.sector, (sectorMap.get(p.sector) ?? 0) + mv);
      if (!best || toNum(p.unrealized_pnl) > toNum(best.unrealized_pnl)) {
        best = p;
      }
      if (!worst || toNum(p.unrealized_pnl) < toNum(worst.unrealized_pnl)) {
        worst = p;
      }
    }

    const allocation = Array.from(sectorMap.entries())
      .map(([sector, mv]) => ({
        sector,
        mv,
        pct: totalMv > 0 ? (mv / totalMv) * 100 : 0,
      }))
      .sort((a, b) => b.mv - a.mv);

    return { sectorAllocation: allocation, bestPos: best, worstPos: worst };
  }, [positions]);

  const gainersCount = positions.filter((p) => toNum(p.unrealized_pnl) >= 0).length;
  const losersCount = positions.filter((p) => toNum(p.unrealized_pnl) < 0).length;
  const holdingsPctReturn =
    summary && toNum(summary.invested_cost) > 0
      ? (toNum(summary.unrealized_pnl) / toNum(summary.invested_cost)) * 100
      : 0;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="flex items-center gap-2 text-base font-bold text-ink-primary">
            <Layers className="h-4 w-4 text-brand" />
            My Holdings ({positions.length})
          </h1>
          <p className="text-[11px] text-ink-muted">
            Open positions, allocation &amp; sector mix, entry cost, live CMP, holding period, and investment thesis
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void loadHoldings()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded border border-subtle bg-elevated px-3 py-1.5 text-xs font-medium text-ink-primary hover:border-brand/50"
          >
            <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
            Refresh Live Prices
          </button>
          <Link
            href="/history"
            className="inline-flex items-center gap-1.5 rounded border border-subtle bg-elevated px-3 py-1.5 text-xs font-medium text-brand hover:border-brand/50"
          >
            Trade History →
          </Link>
          <button
            type="button"
            onClick={() => setAddMoneyOpen(true)}
            className="inline-flex items-center gap-1.5 rounded border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-semibold text-bull hover:bg-emerald-500/25"
          >
            + Add Money
          </button>
          <Link
            href="/desk"
            className="inline-flex items-center gap-1.5 rounded bg-brand px-3 py-1.5 text-xs font-semibold text-slate-950 hover:opacity-90"
          >
            <Plus className="h-3.5 w-3.5" />
            Buy New Stock
          </Link>
        </div>
      </div>

      <ErrorBanner error={error} onRetry={loadHoldings} />

      {actionMsg && (
        <div className="flex items-center justify-between rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs text-bull">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4" />
            {actionMsg}
          </span>
          <button type="button" onClick={() => setActionMsg(null)}>
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {loading && !workspace ? (
        <div className="space-y-4">
          <CardGridSkeleton cards={4} />
          <TableSkeleton rows={5} />
        </div>
      ) : (
        <>
          {/* Compact Portfolio & Holdings KPI Strip */}
          {summary && (
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
              <div className="panel px-3 py-2">
                <div className="text-[10px] text-ink-muted">Net Portfolio Value</div>
                <div className="mt-0.5 num-mono text-base font-bold text-ink-primary">
                  {formatINR(summary.net_equity)}
                </div>
                <div className="text-[10px] text-ink-muted">
                  Init {formatINR(summary.initial_capital)} ·{" "}
                  <span
                    className={cn(
                      "num-mono font-semibold",
                      toNum(summary.net_return_pct) >= 0 ? "text-bull" : "text-bear"
                    )}
                  >
                    {formatPct(summary.net_return_pct)}
                  </span>
                </div>
              </div>

              <div className="panel px-3 py-2">
                <div className="text-[10px] text-ink-muted">Invested Value</div>
                <div className="mt-0.5 num-mono text-base font-bold text-ink-primary">
                  {formatINR(summary.invested_cost)}
                </div>
                <div className="text-[10px] text-ink-muted">
                  {positions.length} active holding{positions.length === 1 ? "" : "s"}
                </div>
              </div>

              <div className="panel px-3 py-2">
                <div className="text-[10px] text-ink-muted">Current Holdings</div>
                <div className="mt-0.5 num-mono text-base font-bold text-ink-primary">
                  {formatINR(summary.market_value)}
                </div>
                <div className="text-[10px] text-ink-muted">
                  Cash:{" "}
                  <span className="num-mono text-ink-secondary">{formatINR(availableCash)}</span>
                </div>
              </div>

              <div className="panel px-3 py-2">
                <div className="text-[10px] text-ink-muted">Unrealized G/L</div>
                <div
                  className={cn(
                    "mt-0.5 num-mono text-base font-bold",
                    toNum(summary.unrealized_pnl) >= 0 ? "text-bull" : "text-bear"
                  )}
                >
                  {formatSignedINR(summary.unrealized_pnl)}
                </div>
                <div className="text-[10px] text-ink-muted">
                  <span
                    className={cn(
                      "num-mono font-semibold",
                      holdingsPctReturn >= 0 ? "text-bull" : "text-bear"
                    )}
                  >
                    {formatPct(holdingsPctReturn)}
                  </span>{" "}
                  · Realized{" "}
                  <span className="num-mono">{formatSignedINR(summary.realized_pnl)}</span>
                </div>
              </div>

              <div className="panel px-3 py-2 col-span-2 sm:col-span-1">
                <div className="text-[10px] text-ink-muted">Winners vs Losers</div>
                <div className="mt-0.5 flex items-center gap-2.5 text-sm font-bold num-mono">
                  <span className="inline-flex items-center gap-1 text-bull">
                    <TrendingUp className="h-3.5 w-3.5" /> {gainersCount}
                  </span>
                  <span className="inline-flex items-center gap-1 text-bear">
                    <TrendingDown className="h-3.5 w-3.5" /> {losersCount}
                  </span>
                </div>
                {bestPos ? (
                  <div className="mt-0.5 flex items-center justify-between gap-2 text-[10px] text-ink-muted">
                    <span className="truncate font-mono text-bull">
                      Best {bestPos.symbol} {formatSignedINR(bestPos.unrealized_pnl)}
                    </span>
                    {worstPos && worstPos.id !== bestPos.id && (
                      <span className="truncate font-mono text-bear">
                        Weak {worstPos.symbol} {formatSignedINR(worstPos.unrealized_pnl)}
                      </span>
                    )}
                  </div>
                ) : (
                  <div className="mt-0.5 text-[10px] text-ink-muted">No open holdings</div>
                )}
              </div>
            </div>
          )}

          {/* Filter Toolbar + View Toggle */}
          <div className="panel space-y-2.5 p-3 text-xs">
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-ink-muted" />
                <input
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Filter held stock..."
                  className="input-terminal w-full py-1.5 pl-8 pr-2.5"
                />
              </div>

              <select
                value={sectorFilter}
                onChange={(e) => setSectorFilter(e.target.value)}
                className="input-terminal px-2.5 py-1.5"
              >
                <option value="ALL">All Sectors ({positions.length})</option>
                {sectors.map((sec) => (
                  <option key={sec} value={sec}>
                    {sec}
                  </option>
                ))}
              </select>

              <select
                value={pnlFilter}
                onChange={(e) => setPnlFilter(e.target.value as typeof pnlFilter)}
                className="input-terminal px-2.5 py-1.5"
              >
                <option value="ALL">All Gainers &amp; Losers</option>
                <option value="GAIN">In Profit Only</option>
                <option value="LOSS">In Loss Only</option>
              </select>

              <select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
                className="input-terminal px-2.5 py-1.5"
              >
                <option value="market_value">Sort: Current Value</option>
                <option value="unrealized_pnl">Sort: ₹ Gain / Loss</option>
                <option value="unrealized_pct">Sort: % Return</option>
                <option value="days_held">Sort: Holding Period</option>
              </select>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-subtle pt-2">
              <span className="text-[11px] text-ink-muted">
                Showing {filteredPositions.length} of {positions.length} holdings
              </span>
              <div className="flex items-center gap-1.5">
                <div className="inline-flex rounded border border-subtle bg-elevated p-0.5 text-[11px]">
                  <button
                    type="button"
                    onClick={() => setViewMode("table")}
                    className={cn(
                      "inline-flex items-center gap-1 rounded px-2.5 py-1 font-medium transition",
                      viewMode === "table"
                        ? "bg-brand text-slate-950"
                        : "text-ink-secondary hover:text-ink-primary"
                    )}
                  >
                    <Table2 className="h-3.5 w-3.5" />
                    Positions Table
                  </button>
                  <button
                    type="button"
                    onClick={() => setViewMode("cards")}
                    className={cn(
                      "inline-flex items-center gap-1 rounded px-2.5 py-1 font-medium transition",
                      viewMode === "cards"
                        ? "bg-brand text-slate-950"
                        : "text-ink-secondary hover:text-ink-primary"
                    )}
                  >
                    <LayoutGrid className="h-3.5 w-3.5" />
                    Thesis Cards
                  </button>
                </div>
              </div>
            </div>
          </div>

          {/* Holdings Content */}
          {filteredPositions.length === 0 ? (
            <div className="panel p-8 text-center text-xs text-ink-muted">
              {positions.length === 0 ? (
                <>
                  You have no open holdings yet. Use{" "}
                  <Link href="/chart" className="text-brand underline">
                    Chart
                  </Link>{" "}
                  or{" "}
                  <Link href="/desk" className="text-brand underline">
                    Trade Terminal
                  </Link>{" "}
                  to buy your first NSE/BSE stock.
                </>
              ) : (
                "No open holdings match your filters."
              )}
            </div>
          ) : viewMode === "table" ? (
            <div className="panel p-4">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[960px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-subtle text-[10px] uppercase tracking-wider text-ink-muted">
                      <th className="py-2 pr-3">Stock &amp; Sector</th>
                      <th className="py-2 px-2 text-right">Qty</th>
                      <th className="py-2 px-2 text-right">Entry Price</th>
                      <th className="py-2 px-2 text-right">
                        <span className="inline-flex items-center gap-1">
                          CMP (Live/EOD)
                        </span>
                      </th>
                      <th className="py-2 px-2 text-right">Invested / Current</th>
                      <th className="py-2 px-2 text-right">% Gain / Loss</th>
                      <th className="py-2 px-2 text-right">Total ₹ P&amp;L</th>
                      <th className="py-2 px-2">
                        <span className="inline-flex items-center gap-1">
                          Holding Period
                        </span>
                      </th>
                      <th className="py-2 pl-2 text-right">
                        <span className="inline-flex items-center gap-1">
                          Actions
                        </span>
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-subtle/70">
                    {filteredPositions.map((pos) => {
                      const unrl = toNum(pos.unrealized_pnl);
                      const pct = toNum(pos.unrealized_pct);
                      const cost = toNum(pos.quantity) * toNum(pos.avg_entry_price);
                      const dur = formatHoldingDuration(
                        pos.days_held,
                        pos.intended_holding_months
                      );
                      return (
                        <tr key={pos.id} className="hover:bg-elevated/40">
                          <td className="py-3 pr-3">
                            <div className="flex items-center gap-1.5">
                              <Link
                                href={`/chart?symbol=${encodeURIComponent(pos.symbol)}&exchange=${pos.exchange}`}
                                className="font-mono text-sm font-bold text-brand hover:underline"
                              >
                                {pos.symbol}
                              </Link>
                              <SegmentBadge segment={pos.segment} />
                            </div>
                            <div className="text-[10px] text-ink-muted">
                              {pos.company_name || pos.symbol} · {pos.sector}
                            </div>
                            {pos.investment_thesis && (
                              <div className="mt-0.5 max-w-[240px] truncate text-[10px] text-ink-secondary">
                                Thesis: {pos.investment_thesis}
                              </div>
                            )}
                          </td>
                          <td className="py-3 px-2 text-right num-mono font-semibold text-ink-primary">
                            {toNum(pos.quantity)}
                          </td>
                          <td className="py-3 px-2 text-right num-mono text-ink-secondary">
                            {formatINR(pos.avg_entry_price)}
                            {pos.opened_at && (
                              <div className="text-[10px] text-ink-muted">
                                {formatDateTimeIST(pos.opened_at, { dateOnly: true })}
                              </div>
                            )}
                          </td>
                          <td className="py-3 px-2 text-right num-mono">
                            <div className="font-semibold text-ink-primary">
                              {formatINR(pos.current_price)}
                            </div>
                            <FreshnessBadge tier={pos.data_freshness} compact />
                          </td>
                          <td className="py-3 px-2 text-right num-mono">
                            <div className="text-ink-muted">{formatINR(cost)}</div>
                            <div className="font-semibold text-ink-primary">
                              {formatINR(pos.market_value)}
                            </div>
                          </td>
                          <td
                            className={cn(
                              "py-3 px-2 text-right num-mono font-bold",
                              pct >= 0 ? "text-bull" : "text-bear"
                            )}
                          >
                            {formatPct(pct)}
                          </td>
                          <td
                            className={cn(
                              "py-3 px-2 text-right num-mono font-bold",
                              unrl >= 0 ? "text-bull" : "text-bear"
                            )}
                          >
                            {formatSignedINR(unrl)}
                          </td>
                          <td className="py-3 px-2">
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
                          <td className="py-3 pl-2 text-right">
                            <div className="inline-flex items-center gap-1.5">
                              <Link
                                href={`/chart?symbol=${encodeURIComponent(pos.symbol)}&exchange=${pos.exchange}`}
                                className="rounded border border-subtle bg-elevated p-1.5 text-brand hover:border-brand/50"
                                title="Open Full Chart"
                              >
                                <LineChart className="h-3.5 w-3.5" />
                              </Link>
                              <Link
                                href={`/desk?symbol=${encodeURIComponent(pos.symbol)}&exchange=${pos.exchange}&segment=${pos.segment}&side=BUY`}
                                className="rounded border border-emerald-500/40 bg-emerald-500/10 px-2 py-1 text-[10px] font-semibold text-bull hover:bg-emerald-500/20"
                              >
                                + Buy
                              </Link>
                              <Link
                                href={`/desk?symbol=${encodeURIComponent(pos.symbol)}&exchange=${pos.exchange}&segment=${pos.segment}&side=SELL`}
                                className="rounded border border-subtle bg-elevated px-2 py-1 text-[10px] font-medium text-ink-primary hover:border-rose-500/50"
                              >
                                Sell
                              </Link>
                              <button
                                type="button"
                                disabled={closingId === pos.id}
                                onClick={() => void handleExitAll(pos)}
                                className="rounded bg-rose-500/15 px-2 py-1 text-[10px] font-semibold text-bear hover:bg-rose-500/25 disabled:opacity-40"
                              >
                                {closingId === pos.id ? "..." : "Exit"}
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          ) : (
            /* Thesis Cards */
            <div className="panel p-4">
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {filteredPositions.map((pos) => {
                  const dur = formatHoldingDuration(
                    pos.days_held,
                    pos.intended_holding_months
                  );
                  const unrl = toNum(pos.unrealized_pnl);
                  return (
                    <div
                      key={pos.id}
                      className="panel-elevated flex flex-col justify-between p-4 space-y-3"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Link
                              href={`/desk?symbol=${encodeURIComponent(pos.symbol)}&exchange=${pos.exchange}`}
                              className="font-mono text-sm font-bold text-brand hover:underline"
                            >
                              {pos.symbol}
                            </Link>
                            <SegmentBadge segment={pos.segment} />
                            <FreshnessBadge tier={pos.data_freshness} compact />
                          </div>
                          <div className="text-[11px] text-ink-muted">
                            {pos.company_name || pos.symbol} · {pos.sector}
                          </div>
                        </div>
                        <div className="text-right num-mono">
                          <div
                            className={cn(
                              "text-sm font-bold",
                              unrl >= 0 ? "text-bull" : "text-bear"
                            )}
                          >
                            {formatSignedINR(pos.unrealized_pnl)}
                          </div>
                          <div
                            className={cn(
                              "text-[11px]",
                              unrl >= 0 ? "text-bull" : "text-bear"
                            )}
                          >
                            {formatPct(pos.unrealized_pct)}
                          </div>
                        </div>
                      </div>

                      <div className="grid grid-cols-3 gap-2 rounded bg-canvas p-2 text-[11px] num-mono">
                        <div>
                          <div className="text-[10px] text-ink-muted">Qty &amp; Avg</div>
                          <div className="font-semibold text-ink-primary">
                            {toNum(pos.quantity)} @ {formatINR(pos.avg_entry_price)}
                          </div>
                        </div>
                        <div>
                          <div className="text-[10px] text-ink-muted">CMP</div>
                          <div className="font-semibold text-ink-primary">
                            {formatINR(pos.current_price)}
                          </div>
                        </div>
                        <div>
                          <div className="text-[10px] text-ink-muted">SL / Target</div>
                          <div className="font-semibold text-ink-secondary">
                            {pos.planned_sl ? formatINR(pos.planned_sl) : "—"} /{" "}
                            {pos.planned_target ? formatINR(pos.planned_target) : "—"}
                          </div>
                        </div>
                      </div>

                      <div className="space-y-1">
                        <div className="flex items-center justify-between text-[11px]">
                          <span className="font-medium text-ink-primary">
                            Held: {dur.heldLabel}
                            {pos.opened_at
                              ? ` (since ${formatDateTimeIST(pos.opened_at, { dateOnly: true })})`
                              : ""}
                          </span>
                          <span className="text-ink-muted">{dur.statusText}</span>
                        </div>
                        {dur.targetLabel && (
                          <div className="h-1.5 w-full rounded-full bg-canvas">
                            <div
                              className="h-1.5 rounded-full bg-brand transition-all"
                              style={{ width: `${dur.progressPct}%` }}
                            />
                          </div>
                        )}
                      </div>

                      <div className="rounded border border-subtle/70 bg-canvas/60 p-2.5 text-[11px]">
                        <div className="mb-0.5 flex items-center justify-between text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                          <span>Investment Thesis</span>
                          {pos.strategy_name && (
                            <span className="text-brand">{pos.strategy_name}</span>
                          )}
                        </div>
                        <p className="text-ink-secondary">
                          {pos.investment_thesis ||
                            "No written thesis captured on entry. Add notes via Trading Journal."}
                        </p>
                      </div>

                      <div className="flex items-center justify-between gap-2 pt-1 text-[11px]">
                        <Link
                          href={`/desk?symbol=${encodeURIComponent(pos.symbol)}&exchange=${pos.exchange}`}
                          className="inline-flex items-center gap-1 rounded border border-subtle bg-canvas px-2.5 py-1 text-ink-primary hover:border-brand/50"
                        >
                          <CandlestickChart className="h-3 w-3 text-brand" />
                          View Chart
                        </Link>
                        <Link
                          href={`/desk?symbol=${encodeURIComponent(pos.symbol)}&exchange=${pos.exchange}&segment=${pos.segment}&side=SELL`}
                          className="rounded bg-rose-500/15 px-3 py-1 font-semibold text-bear hover:bg-rose-500/25"
                        >
                          Partial / Full Exit
                        </Link>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
          {/* Recent Orders (Last 10 Open & Executed) */}
          <div className="panel p-4 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-xs font-bold uppercase tracking-wider text-ink-primary">
                Recent Orders (Last 10 Open &amp; Executed)
              </h2>
              <Link
                href="/history"
                className="text-[11px] font-semibold text-brand hover:underline"
              >
                View Full History →
              </Link>
            </div>
            {recentOrders.length === 0 ? (
              <div className="rounded border border-dashed border-subtle p-4 text-center text-xs text-ink-muted">
                No open or executed orders yet.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[680px] border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-subtle text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                      <th className="py-2 pr-3">Symbol</th>
                      <th className="py-2 px-2">Side</th>
                      <th className="py-2 px-2">Type</th>
                      <th className="py-2 px-2 text-right">Qty</th>
                      <th className="py-2 px-2 text-right">Price / Fill</th>
                      <th className="py-2 px-2">Status</th>
                      <th className="py-2 pl-2 text-right">Time</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recentOrders.map((ord) => {
                      const fillPrice =
                        ord.executions && ord.executions.length > 0
                          ? ord.executions[0].fill_price
                          : ord.limit_price ?? ord.stop_price ?? null;
                      const isOpen = [
                        "OPEN",
                        "PENDING",
                        "TRIGGERED",
                        "PARTIALLY_FILLED",
                      ].includes(String(ord.status || "").toUpperCase());
                      return (
                        <tr
                          key={ord.id}
                          className="border-b border-subtle/60 hover:bg-elevated/60"
                        >
                          <td className="py-2 pr-3 font-mono font-semibold text-ink-primary">
                            {ord.symbol}
                          </td>
                          <td className="py-2 px-2">
                            <span
                              className={cn(
                                "rounded px-1.5 py-0.5 text-[10px] font-bold",
                                ord.side === "BUY"
                                  ? "bg-emerald-500/15 text-bull"
                                  : "bg-rose-500/15 text-bear"
                              )}
                            >
                              {ord.side}
                            </span>
                          </td>
                          <td className="py-2 px-2 font-mono text-[11px] text-ink-secondary">
                            {ord.order_type}
                          </td>
                          <td className="py-2 px-2 text-right num-mono text-ink-primary">
                            {toNum(ord.filled_quantity) > 0 && isOpen
                              ? `${toNum(ord.filled_quantity)} / ${toNum(ord.quantity)}`
                              : toNum(ord.quantity)}
                          </td>
                          <td className="py-2 px-2 text-right num-mono text-ink-secondary">
                            {fillPrice !== null ? formatINR(fillPrice) : "MKT"}
                          </td>
                          <td className="py-2 px-2">
                            <span
                              className={cn(
                                "rounded-full border px-2 py-0.5 text-[10px] font-semibold",
                                isOpen
                                  ? "border-amber-500/40 bg-amber-500/15 text-warn"
                                  : "border-emerald-500/40 bg-emerald-500/15 text-bull"
                              )}
                            >
                              {ord.status}
                            </span>
                          </td>
                          <td className="py-2 pl-2 text-right text-[11px] text-ink-muted">
                            {formatDateTimeIST(ord.created_at)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Zerodha-Style Portfolio Analytics Donut Charts (Bottom) */}
          <PortfolioAnalyticsDonuts positions={positions} />
        </>
      )}
      <AddMoneyModal
        open={addMoneyOpen}
        onClose={() => setAddMoneyOpen(false)}
        onSuccess={(msg) => {
          setActionMsg(msg);
          void loadHoldings();
        }}
      />
    </div>
  );
}
