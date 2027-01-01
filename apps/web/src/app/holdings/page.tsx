"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  CandlestickChart,
  CheckCircle2,
  Clock,
  Layers,
  LineChart,
  Plus,
  RefreshCw,
  X,
} from "lucide-react";
import { AddMoneyModal } from "@/components/AddMoneyModal";
import { ErrorBanner } from "@/components/ErrorBanner";
import { FreshnessBadge, SegmentBadge } from "@/components/FreshnessBadge";
import { PortfolioAnalyticsDonuts } from "@/components/PortfolioAnalyticsDonuts";
import { CardGridSkeleton, TableSkeleton } from "@/components/Skeleton";
import {
  TradeLabHeader,
  type TradeLabTabId,
} from "@/components/TradeLabHeader";
import { TradeLabTabPanels } from "@/components/TradeLabTabPanels";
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
import type {
  PortfolioWorkspaceResponse,
  PositionView,
  TradeHistoryItem,
  WatchlistRecord,
} from "@/types/api";

type SortKey =
  | "symbol"
  | "quantity"
  | "avg_entry_price"
  | "current_price"
  | "market_value"
  | "unrealized_pct"
  | "unrealized_pnl"
  | "days_held";

export default function MyHoldingsPage() {
  const router = useRouter();
  const {
    activePortfolioId,
    activePortfolio,
    marketStatus,
    refreshPortfolios,
  } = useWorkspace();
  const [activeTab, setActiveTab] = useState<TradeLabTabId>("holdings");
  const [closedTrades, setClosedTrades] = useState<TradeHistoryItem[]>([]);
  const [watchlists, setWatchlists] = useState<WatchlistRecord[]>([]);
  const [workspace, setWorkspace] = useState<PortfolioWorkspaceResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [addMoneyOpen, setAddMoneyOpen] = useState(false);
  const [closingId, setClosingId] = useState<string | null>(null);
  const [sortKey, setSortKey] = useState<SortKey>("market_value");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");

  function handleSort(key: SortKey) {
    if (sortKey === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir(key === "symbol" ? "asc" : "desc");
    }
  }

  function renderSortIcon(key: SortKey) {
    if (sortKey !== key) {
      return <ArrowUpDown className="h-3 w-3 opacity-45" aria-hidden="true" />;
    }
    return sortDir === "asc" ? (
      <ArrowUp className="h-3 w-3 text-brand" aria-hidden="true" />
    ) : (
      <ArrowDown className="h-3 w-3 text-brand" aria-hidden="true" />
    );
  }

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

  useEffect(() => {
    if (activeTab !== "watchlist") return;
    quantApi
      .listWatchlists(false)
      .then(setWatchlists)
      .catch(() => setWatchlists([]));
  }, [activeTab]);

  useEffect(() => {
    if (activeTab !== "closed" || !activePortfolioId) return;
    quantApi
      .getTradeHistory(activePortfolioId, { side: "SELL" })
      .then((res) => setClosedTrades(res.trades ?? []))
      .catch(() => setClosedTrades([]));
  }, [activeTab, activePortfolioId]);

  async function handleCancelOrder(orderId: string) {
    try {
      await quantApi.cancelOrder(orderId);
      await Promise.all([loadHoldings(), refreshPortfolios()]);
    } catch (err) {
      setError(err);
    }
  }

  async function handleModifyOrder(
    orderId: string,
    payload: { quantity?: number; limit_price?: number; stop_price?: number }
  ) {
    try {
      await quantApi.modifyOrder(orderId, payload);
      setActionMsg("Order updated.");
      await Promise.all([loadHoldings(), refreshPortfolios()]);
    } catch (err) {
      setError(err);
      throw err;
    }
  }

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

  const sortedPositions = useMemo(() => {
    const dir = sortDir === "asc" ? 1 : -1;
    return [...positions].sort((a, b) => {
      if (sortKey === "symbol") {
        return a.symbol.localeCompare(b.symbol) * dir;
      }
      if (sortKey === "days_held") {
        return ((a.days_held ?? 0) - (b.days_held ?? 0)) * dir;
      }
      return (toNum(a[sortKey]) - toNum(b[sortKey])) * dir;
    });
  }, [positions, sortKey, sortDir]);

  return (
    <div className="space-y-4">
      <TradeLabHeader
        portfolio={summary ?? null}
        marketStatus={marketStatus}
        activeTab={activeTab}
        onTabChange={setActiveTab}
      />

      {activeTab !== "holdings" ? (
        <>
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
          <TradeLabTabPanels
            tab={activeTab}
            portfolio={summary ?? null}
            positions={positions}
            orders={workspace?.orders ?? []}
            closedTrades={closedTrades}
            ledger={workspace?.ledger ?? []}
            watchlists={watchlists}
            onSelectSymbol={(sym, ex) =>
              router.push(`/desk?symbol=${encodeURIComponent(sym)}&exchange=${ex}`)
            }
            onCancelOrder={(id) => void handleCancelOrder(id)}
            onModifyOrder={handleModifyOrder}
            onOpenAddMoney={() => setAddMoneyOpen(true)}
          />
        </>
      ) : (
        <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="flex items-center gap-2 text-sm font-bold text-ink-primary">
          <Layers className="h-4 w-4 text-brand" />
          Open Holdings
          <span className="rounded-full border border-subtle bg-elevated px-2 py-0.5 font-mono text-[10px] font-semibold text-ink-secondary">
            {positions.length}
          </span>
        </h1>
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => void loadHoldings()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-subtle bg-elevated px-2.5 py-1.5 text-xs font-medium text-ink-primary hover:border-brand/50"
          >
            <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
            Refresh
          </button>
          <button
            type="button"
            onClick={() => setAddMoneyOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1.5 text-xs font-semibold text-bull hover:bg-emerald-500/25"
          >
            + Add Money
          </button>
          <Link
            href="/desk"
            className="inline-flex items-center gap-1.5 rounded-lg bg-brand px-3 py-1.5 text-xs font-semibold text-white hover:opacity-90"
          >
            <Plus className="h-3.5 w-3.5" />
            Buy Stock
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
          {/* Holdings Content */}
          {sortedPositions.length === 0 ? (
            <div className="panel p-8 text-center text-xs text-ink-muted">
              You have no open holdings yet. Use{" "}
              <Link href="/chart" className="text-brand underline">
                Chart
              </Link>{" "}
              or{" "}
              <Link href="/desk" className="text-brand underline">
                Trade Terminal
              </Link>{" "}
              to buy your first NSE/BSE stock.
            </div>
          ) : (
            <div className="panel p-4">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[960px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-subtle text-[10px] uppercase tracking-wider text-ink-muted">
                      <th className="py-2 pr-3">
                        <button
                          type="button"
                          onClick={() => handleSort("symbol")}
                          className={cn(
                            "inline-flex items-center gap-1 uppercase transition hover:text-ink-primary",
                            sortKey === "symbol" && "text-ink-primary"
                          )}
                        >
                          Stock &amp; Sector
                          {renderSortIcon("symbol")}
                        </button>
                      </th>
                      <th className="py-2 px-2 text-right">
                        <button
                          type="button"
                          onClick={() => handleSort("quantity")}
                          className={cn(
                            "inline-flex items-center gap-1 uppercase transition hover:text-ink-primary",
                            sortKey === "quantity" && "text-ink-primary"
                          )}
                        >
                          Qty
                          {renderSortIcon("quantity")}
                        </button>
                      </th>
                      <th className="py-2 px-2 text-right">
                        <button
                          type="button"
                          onClick={() => handleSort("avg_entry_price")}
                          className={cn(
                            "inline-flex items-center gap-1 uppercase transition hover:text-ink-primary",
                            sortKey === "avg_entry_price" && "text-ink-primary"
                          )}
                        >
                          Entry Price
                          {renderSortIcon("avg_entry_price")}
                        </button>
                      </th>
                      <th className="py-2 px-2 text-right">
                        <button
                          type="button"
                          onClick={() => handleSort("current_price")}
                          className={cn(
                            "inline-flex items-center gap-1 uppercase transition hover:text-ink-primary",
                            sortKey === "current_price" && "text-ink-primary"
                          )}
                        >
                          CMP (Live/EOD)
                          {renderSortIcon("current_price")}
                        </button>
                      </th>
                      <th className="py-2 px-2 text-right">
                        <button
                          type="button"
                          onClick={() => handleSort("market_value")}
                          className={cn(
                            "inline-flex items-center gap-1 uppercase transition hover:text-ink-primary",
                            sortKey === "market_value" && "text-ink-primary"
                          )}
                        >
                          Invested / Current
                          {renderSortIcon("market_value")}
                        </button>
                      </th>
                      <th className="py-2 px-2 text-right">
                        <button
                          type="button"
                          onClick={() => handleSort("unrealized_pct")}
                          className={cn(
                            "inline-flex items-center gap-1 uppercase transition hover:text-ink-primary",
                            sortKey === "unrealized_pct" && "text-ink-primary"
                          )}
                        >
                          % Gain / Loss
                          {renderSortIcon("unrealized_pct")}
                        </button>
                      </th>
                      <th className="py-2 px-2 text-right">
                        <button
                          type="button"
                          onClick={() => handleSort("unrealized_pnl")}
                          className={cn(
                            "inline-flex items-center gap-1 uppercase transition hover:text-ink-primary",
                            sortKey === "unrealized_pnl" && "text-ink-primary"
                          )}
                        >
                          Total ₹ P&amp;L
                          {renderSortIcon("unrealized_pnl")}
                        </button>
                      </th>
                      <th className="py-2 px-2">
                        <button
                          type="button"
                          onClick={() => handleSort("days_held")}
                          className={cn(
                            "inline-flex items-center gap-1 uppercase transition hover:text-ink-primary",
                            sortKey === "days_held" && "text-ink-primary"
                          )}
                        >
                          Holding Period
                          {renderSortIcon("days_held")}
                        </button>
                      </th>
                      <th className="py-2 pl-2 text-right">
                        <span className="inline-flex items-center gap-1">
                          Actions
                        </span>
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-subtle/70">
                    {sortedPositions.map((pos) => {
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
          )}
          {/* Zerodha-Style Portfolio Analytics Donut Charts (Bottom) */}
          <PortfolioAnalyticsDonuts positions={positions} />
        </>
      )}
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
