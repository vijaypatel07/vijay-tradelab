"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Calendar,
  Clock,
  Download,
  Filter,
  History,
  LineChart,
  Printer,
  RefreshCw,
} from "lucide-react";
import { ErrorBanner } from "@/components/ErrorBanner";
import { FreshnessBadge, SegmentBadge, SideBadge } from "@/components/FreshnessBadge";
import { HelpTip } from "@/components/HelpTip";
import { CardGridSkeleton, TableSkeleton } from "@/components/Skeleton";
import { useWorkspace } from "@/context/WorkspaceContext";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import {
  downloadCSV,
  formatDateTimeIST,
  formatINR,
  formatPct,
  formatSignedINR,
  toNum,
} from "@/lib/format";
import type { PeriodPnlSummary, TradeHistoryItem, TradeHistoryResponse } from "@/types/api";

export default function TradeHistoryPage() {
  const { activePortfolioId, activePortfolio } = useWorkspace();
  const [data, setData] = useState<TradeHistoryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  const [symbolFilter, setSymbolFilter] = useState("");
  const [sideFilter, setSideFilter] = useState<"" | "BUY" | "SELL">("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [sortBy, setSortBy] = useState<
    | "executed_at"
    | "realized_net_pnl"
    | "pnl_pct"
    | "holding_days"
    | "execution_price"
    | "quantity"
  >("executed_at");
  const [sortDir, setSortDir] = useState<"desc" | "asc">("desc");
  const [viewTab, setViewTab] = useState<"CLOSED" | "ALL" | "MONTHLY" | "YEARLY">("CLOSED");

  const loadHistory = useCallback(async () => {
    if (!activePortfolioId) {
      setData(null);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await quantApi.getTradeHistory(activePortfolioId, {
        symbol: symbolFilter.trim() || undefined,
        side: sideFilter || undefined,
        date_from: dateFrom ? `${dateFrom}T00:00:00Z` : undefined,
        date_to: dateTo ? `${dateTo}T23:59:59Z` : undefined,
        sort_by: sortBy,
        sort_dir: sortDir,
      });
      setData(res);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [
    activePortfolioId,
    symbolFilter,
    sideFilter,
    dateFrom,
    dateTo,
    sortBy,
    sortDir,
  ]);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  const closedTrades = useMemo(
    () => (data?.trades ?? []).filter((t) => t.side === "SELL"),
    [data?.trades]
  );

  function handleExportCsv() {
    if (!data) return;
    downloadCSV(
      `vijay_tradelab_trade_history_${activePortfolio?.name ?? "portfolio"}.csv`,
      [
        "Trade ID",
        "Entry Date (IST)",
        "Exit / Exec Date (IST)",
        "Symbol",
        "Company",
        "Exchange",
        "Segment",
        "Side",
        "Order Type",
        "Quantity",
        "Entry Price (INR)",
        "Exit / Fill Price (INR)",
        "Holding Days",
        "Holding Period",
        "Invested Value (INR)",
        "Exit Value (INR)",
        "Charges (INR)",
        "Realized Net PnL (INR)",
        "Gain / Loss %",
        "Strategy",
        "Data Source",
        "Simulation Tag",
      ],
      data.trades.map((t: TradeHistoryItem) => [
        t.trade_id,
        t.entry_at ? formatDateTimeIST(t.entry_at, { includeSeconds: true }) : "",
        formatDateTimeIST(t.executed_at, { includeSeconds: true }),
        t.symbol,
        t.stock_name,
        t.exchange,
        t.segment,
        t.side,
        t.order_type,
        t.quantity,
        t.entry_price ?? t.execution_price,
        t.exit_price ?? t.execution_price,
        t.holding_days ?? "",
        t.holding_period_label,
        t.invested_value ?? "",
        t.exit_value ?? "",
        t.charges,
        t.realized_net_pnl,
        t.pnl_pct ?? "",
        t.strategy_name ?? "",
        `${t.data_source} (${t.data_freshness})`,
        t.simulation_label,
      ])
    );
  }

  return (
    <div className="space-y-4">
      <div className="no-print flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="flex items-center gap-2 text-base font-bold text-ink-primary">
            <History className="h-4 w-4 text-brand" />
            Permanent Trade History &amp; Performance Details
          </h1>
          <p className="text-[11px] text-ink-muted">
            Entry price, exit price, holding period, % gain / % loss, total realized gain &amp; permanent multi-year audit log
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleExportCsv}
            disabled={!data || data.trades.length === 0}
            className="inline-flex items-center gap-1.5 rounded border border-subtle bg-elevated px-3 py-1.5 text-xs font-medium text-ink-primary hover:border-brand/50 disabled:opacity-40"
          >
            <Download className="h-3.5 w-3.5 text-brand" />
            Export CSV
          </button>
          <HelpTip topic="history_export_csv" />
          <button
            type="button"
            onClick={() => window.print()}
            className="inline-flex items-center gap-1.5 rounded border border-subtle bg-elevated px-3 py-1.5 text-xs font-medium text-ink-primary hover:border-brand/50"
          >
            <Printer className="h-3.5 w-3.5" />
            Print Report
          </button>
          <HelpTip topic="history_print_report" />
          <button
            type="button"
            onClick={() => void loadHistory()}
            disabled={loading}
            className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2.5 py-1.5 text-xs text-ink-secondary hover:text-ink-primary"
          >
            <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
            Refresh
          </button>
        </div>
      </div>

      <ErrorBanner error={error} onRetry={loadHistory} />

      {/* Filters & Sorting */}
      <div className="no-print panel p-3.5">
        <div className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
          <Filter className="h-3.5 w-3.5 text-brand" />
          Filter &amp; Sort Ledger
        </div>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-6">
          <input
            type="text"
            aria-label="Filter by stock symbol"
            value={symbolFilter}
            onChange={(e) => setSymbolFilter(e.target.value)}
            placeholder="Stock symbol (e.g. TCS)..."
            className="input-terminal px-2.5 py-1.5 text-xs"
          />
          <select
            aria-label="Filter by trade side"
            value={sideFilter}
            onChange={(e) => setSideFilter(e.target.value as "" | "BUY" | "SELL")}
            className="input-terminal px-2.5 py-1.5 text-xs"
          >
            <option value="">All Sides (BUY &amp; SELL)</option>
            <option value="BUY">BUY Entries Only</option>
            <option value="SELL">SELL Exits Only</option>
          </select>
          <input
            type="date"
            aria-label="Filter executions from date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="input-terminal px-2.5 py-1.5 text-xs"
          />
          <input
            type="date"
            aria-label="Filter executions through date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            className="input-terminal px-2.5 py-1.5 text-xs"
          />
          <select
            aria-label="Sort trade history by"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
            className="input-terminal px-2.5 py-1.5 text-xs"
          >
            <option value="executed_at">Sort: Execution Date</option>
            <option value="realized_net_pnl">Sort: ₹ Net Gain / Loss</option>
            <option value="pnl_pct">Sort: % Gain / Loss</option>
            <option value="holding_days">Sort: Holding Period</option>
            <option value="execution_price">Sort: Exit / Fill Price</option>
            <option value="quantity">Sort: Quantity</option>
          </select>
          <select
            aria-label="Sort direction"
            value={sortDir}
            onChange={(e) => setSortDir(e.target.value as "desc" | "asc")}
            className="input-terminal px-2.5 py-1.5 text-xs"
          >
            <option value="desc">Descending</option>
            <option value="asc">Ascending</option>
          </select>
        </div>
      </div>

      {/* KPI Totals */}
      {loading && !data ? (
        <div className="space-y-4">
          <CardGridSkeleton cards={5} />
          <TableSkeleton rows={6} />
        </div>
      ) : data && (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <div className="panel p-3.5">
              <div className="flex items-center gap-1 text-[11px] text-ink-muted">
                Total Net Gain / Loss
                <HelpTip topic="history_net_realized" />
              </div>
              <div
                className={cn(
                  "mt-1 num-mono text-xl font-bold",
                  toNum(data.total_realized_pnl) >= 0 ? "text-bull" : "text-bear"
                )}
              >
                {formatSignedINR(data.total_realized_pnl)}
              </div>
              <div
                className={cn(
                  "num-mono text-[11px] font-semibold",
                  toNum(data.overall_return_pct) >= 0 ? "text-bull" : "text-bear"
                )}
              >
                {formatPct(data.overall_return_pct)} overall closed return
              </div>
            </div>

            <div className="panel p-3.5">
              <div className="flex items-center gap-1 text-[11px] text-ink-muted">
                Total Gross Profits
                <HelpTip topic="history_gross_profits" />
              </div>
              <div className="mt-1 num-mono text-xl font-bold text-bull">
                +{formatINR(data.total_gain_inr)}
              </div>
              <div className="text-[10px] text-ink-muted">
                {data.winning_trades_count ?? 0} winning exits
              </div>
            </div>

            <div className="panel p-3.5">
              <div className="flex items-center gap-1 text-[11px] text-ink-muted">
                Total Losses
                <HelpTip topic="history_total_losses" />
              </div>
              <div className="mt-1 num-mono text-xl font-bold text-bear">
                -{formatINR(data.total_loss_inr)}
              </div>
              <div className="text-[10px] text-ink-muted">
                {data.losing_trades_count ?? 0} losing exits
              </div>
            </div>

            <div className="panel p-3.5">
              <div className="flex items-center gap-1 text-[11px] text-ink-muted">
                Closed Exits &amp; Win Rate
                <HelpTip topic="history_win_rate" />
              </div>
              <div className="mt-1 num-mono text-xl font-bold text-ink-primary">
                {toNum(data.win_rate_pct).toFixed(1)}%
              </div>
              <div className="text-[10px] text-ink-muted">
                {data.closed_trades_count ?? 0} closed / {data.total_count} total fills
              </div>
            </div>

            <div className="panel p-3.5">
              <div className="flex items-center gap-1 text-[11px] text-ink-muted">
                Avg Holding &amp; Fees
                <HelpTip topic="history_avg_hold_fees" />
              </div>
              <div className="mt-1 num-mono text-xl font-bold text-ink-primary">
                {toNum(data.avg_holding_days).toFixed(1)} days
              </div>
              <div className="num-mono text-[10px] text-warn">
                Fees: {formatINR(data.total_charges)}
              </div>
            </div>
          </div>

          {/* Sub-View Tabs */}
          <div className="no-print flex flex-wrap items-center gap-1.5">
            {[
              { id: "CLOSED", label: `Closed Trades P&L (${closedTrades.length})` },
              { id: "ALL", label: `All Executions Log (${data.total_count})` },
              { id: "MONTHLY", label: `Monthly P&L (${data.monthly_summaries.length})` },
              { id: "YEARLY", label: `Yearly Summary (${data.yearly_summaries.length})` },
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setViewTab(tab.id as typeof viewTab)}
                className={cn(
                  "rounded-md border px-3 py-1.5 text-xs font-semibold transition",
                  viewTab === tab.id
                    ? "border-brand bg-brand/15 text-brand"
                    : "border-subtle bg-elevated text-ink-secondary hover:text-ink-primary"
                )}
              >
                {tab.label}
              </button>
            ))}
            <HelpTip topic="history_views" />
          </div>

          {/* Completed Closed Trades P&L Details */}
          {viewTab === "CLOSED" && (
            <div className="panel p-4">
              {closedTrades.length === 0 ? (
                <div className="p-8 text-center text-xs text-ink-muted">
                  No closed SELL trades recorded yet. Once you sell full or partial holdings, complete Entry Price, Exit Price, Holding Period, and % Gain / Loss details appear here permanently.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[980px] text-left text-xs">
                    <thead>
                      <tr className="border-b border-subtle text-[10px] uppercase tracking-wider text-ink-muted">
                        <th className="py-2 pr-2">Stock</th>
                        <th className="py-2 px-2">Entry → Exit Date (IST)</th>
                        <th className="py-2 px-2">Holding Period</th>
                        <th className="py-2 px-2 text-right">Qty</th>
                        <th className="py-2 px-2 text-right">
                          <span className="inline-flex items-center gap-1">
                            Entry Price
                            <HelpTip topic="history_entry_price" />
                          </span>
                        </th>
                        <th className="py-2 px-2 text-right">Exit Price</th>
                        <th className="py-2 px-2 text-right">
                          <span className="inline-flex items-center gap-1">
                            Charges
                            <HelpTip topic="history_charges" />
                          </span>
                        </th>
                        <th className="py-2 px-2 text-right">% Gain / Loss</th>
                        <th className="py-2 pl-2 text-right">Total ₹ Gain / Loss</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-subtle/70">
                      {closedTrades.map((t) => {
                        const netPnl = toNum(t.realized_net_pnl);
                        const pct = toNum(t.pnl_pct);
                        return (
                          <tr key={t.trade_id} className="hover:bg-elevated/40">
                            <td className="py-2.5 pr-2">
                              <Link
                                href={`/chart?symbol=${encodeURIComponent(t.symbol)}&exchange=${t.exchange}`}
                                className="inline-flex items-center gap-1 font-mono font-bold text-brand hover:underline"
                              >
                                {t.symbol}
                                <LineChart className="h-3 w-3" />
                              </Link>
                              <div className="flex items-center gap-1 text-[10px] text-ink-muted">
                                <span>{t.stock_name}</span>
                                <SegmentBadge segment={t.segment} />
                              </div>
                            </td>
                            <td className="py-2.5 px-2 text-[11px] text-ink-secondary">
                              <div>
                                In:{" "}
                                {t.entry_at
                                  ? formatDateTimeIST(t.entry_at, { dateOnly: true })
                                  : "—"}
                              </div>
                              <div className="text-ink-muted">
                                Out: {formatDateTimeIST(t.executed_at)}
                              </div>
                            </td>
                            <td className="py-2.5 px-2">
                              <div className="flex items-center gap-1 font-medium text-ink-primary">
                                <Clock className="h-3 w-3 text-brand" />
                                {t.holding_period_label || `${t.holding_days ?? 0}d`}
                              </div>
                              {t.intended_holding_months && (
                                <div className="text-[10px] text-ink-muted">
                                  Goal: {t.intended_holding_months}m
                                </div>
                              )}
                            </td>
                            <td className="py-2.5 px-2 text-right num-mono">
                              {toNum(t.quantity)}
                            </td>
                            <td className="py-2.5 px-2 text-right num-mono text-ink-secondary">
                              {t.entry_price ? formatINR(t.entry_price) : "—"}
                              <div className="text-[10px] text-ink-muted">
                                Cost: {formatINR(t.invested_value)}
                              </div>
                            </td>
                            <td className="py-2.5 px-2 text-right num-mono font-semibold text-ink-primary">
                              {formatINR(t.exit_price ?? t.execution_price)}
                              <div className="text-[10px] font-normal text-ink-muted">
                                Val: {formatINR(t.exit_value)}
                              </div>
                            </td>
                            <td className="py-2.5 px-2 text-right num-mono text-warn">
                              {formatINR(t.charges)}
                            </td>
                            <td
                              className={cn(
                                "py-2.5 px-2 text-right num-mono font-bold",
                                pct >= 0 ? "text-bull" : "text-bear"
                              )}
                            >
                              {formatPct(pct)}
                            </td>
                            <td
                              className={cn(
                                "py-2.5 pl-2 text-right num-mono font-bold",
                                netPnl >= 0 ? "text-bull" : "text-bear"
                              )}
                            >
                              {formatSignedINR(netPnl)}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {/* Full Raw Execution Log */}
          {viewTab === "ALL" && (
            <div className="panel p-4">
              {data.trades.length === 0 ? (
                <div className="p-8 text-center text-xs text-ink-muted">
                  No virtual executions match the current filter. Place trades on the{" "}
                  <Link href="/desk" className="text-brand underline">
                    Trade Terminal
                  </Link>{" "}
                  to build your multi-year record.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[1000px] text-left text-xs">
                    <thead>
                      <tr className="border-b border-subtle text-[10px] uppercase tracking-wider text-ink-muted">
                        <th className="py-2 pr-2">Date / Time (IST)</th>
                        <th className="py-2 px-2">Stock</th>
                        <th className="py-2 px-2">Side / Type</th>
                        <th className="py-2 px-2 text-right">Qty</th>
                        <th className="py-2 px-2 text-right">Entry Price</th>
                        <th className="py-2 px-2 text-right">Exit / Fill Price</th>
                        <th className="py-2 px-2">Holding</th>
                        <th className="py-2 px-2 text-right">
                          <span className="inline-flex items-center gap-1">
                            Charges
                            <HelpTip topic="history_charges" />
                          </span>
                        </th>
                        <th className="py-2 px-2 text-right">% P&amp;L</th>
                        <th className="py-2 px-2 text-right">Net ₹ P&amp;L</th>
                        <th className="py-2 pl-2 text-right">
                          <span className="inline-flex items-center gap-1">
                            Provenance
                            <HelpTip topic="history_provenance" />
                          </span>
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-subtle/70">
                      {data.trades.map((t) => (
                        <tr key={t.trade_id} className="hover:bg-elevated/40">
                          <td className="py-2.5 pr-2 text-[11px] text-ink-muted whitespace-nowrap">
                            {formatDateTimeIST(t.executed_at)}
                          </td>
                          <td className="py-2.5 px-2">
                            <Link
                              href={`/chart?symbol=${encodeURIComponent(t.symbol)}&exchange=${t.exchange}`}
                              className="inline-flex items-center gap-1 font-mono font-bold text-brand hover:underline"
                            >
                              {t.symbol}
                              <LineChart className="h-3 w-3" />
                            </Link>
                            <div className="text-[10px] text-ink-muted">{t.stock_name}</div>
                          </td>
                          <td className="py-2.5 px-2">
                            <div className="flex items-center gap-1">
                              <SideBadge side={t.side} />
                              <SegmentBadge segment={t.segment} />
                              <span className="text-[10px] text-ink-muted">{t.order_type}</span>
                            </div>
                          </td>
                          <td className="py-2.5 px-2 text-right num-mono">
                            {toNum(t.quantity)}
                          </td>
                          <td className="py-2.5 px-2 text-right num-mono text-ink-secondary">
                            {formatINR(t.entry_price ?? t.execution_price)}
                          </td>
                          <td className="py-2.5 px-2 text-right num-mono font-semibold text-ink-primary">
                            {t.side === "SELL"
                              ? formatINR(t.exit_price ?? t.execution_price)
                              : "OPEN LOT"}
                          </td>
                          <td className="py-2.5 px-2 text-[11px] text-ink-secondary">
                            {t.side === "SELL"
                              ? t.holding_period_label || `${t.holding_days ?? 0}d`
                              : t.intended_holding_months
                                ? `Goal: ${t.intended_holding_months}m`
                                : "Active"}
                          </td>
                          <td className="py-2.5 px-2 text-right num-mono text-warn">
                            {formatINR(t.charges)}
                          </td>
                          <td
                            className={cn(
                              "py-2.5 px-2 text-right num-mono font-semibold",
                              t.side === "BUY"
                                ? "text-ink-muted"
                                : toNum(t.pnl_pct) >= 0
                                  ? "text-bull"
                                  : "text-bear"
                            )}
                          >
                            {t.side === "SELL" && t.pnl_pct !== null && t.pnl_pct !== undefined
                              ? formatPct(t.pnl_pct)
                              : "—"}
                          </td>
                          <td
                            className={cn(
                              "py-2.5 px-2 text-right num-mono font-bold",
                              t.side === "BUY"
                                ? "text-ink-muted"
                                : toNum(t.realized_net_pnl) >= 0
                                  ? "text-bull"
                                  : "text-bear"
                            )}
                          >
                            {t.side === "SELL" ? formatSignedINR(t.realized_net_pnl) : "—"}
                          </td>
                          <td className="py-2.5 pl-2 text-right">
                            <div className="inline-flex items-center gap-1">
                              <FreshnessBadge
                                tier={t.data_freshness}
                                source={t.data_source}
                                compact
                              />
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {(viewTab === "MONTHLY" || viewTab === "YEARLY") && (
            <div className="panel p-4">
              <div className="mb-3 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-ink-primary">
                <Calendar className="h-4 w-4 text-brand" />
                {viewTab === "MONTHLY" ? "Month-by-Month Summary" : "Annual Summary"}
              </div>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[680px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-subtle text-[10px] uppercase tracking-wider text-ink-muted">
                      <th className="py-2 pr-3">Period</th>
                      <th className="py-2 px-2 text-right">Executions</th>
                      <th className="py-2 px-2 text-right">Buys / Sells</th>
                      <th className="py-2 px-2 text-right">Win / Loss Exits</th>
                      <th className="py-2 px-2 text-right">
                        <span className="inline-flex items-center gap-1">
                          Turnover
                          <HelpTip topic="history_turnover" />
                        </span>
                      </th>
                      <th className="py-2 px-2 text-right">Total Charges</th>
                      <th className="py-2 pl-2 text-right">Realized Net P&amp;L</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-subtle/70">
                    {(viewTab === "MONTHLY"
                      ? data.monthly_summaries
                      : data.yearly_summaries
                    ).map((row: PeriodPnlSummary) => (
                      <tr key={row.period} className="hover:bg-elevated/40">
                        <td className="py-2.5 pr-3 font-mono font-bold text-ink-primary">
                          {row.period}
                        </td>
                        <td className="py-2.5 px-2 text-right num-mono">{row.trades}</td>
                        <td className="py-2.5 px-2 text-right num-mono text-ink-secondary">
                          {row.buy_trades} / {row.sell_trades}
                        </td>
                        <td className="py-2.5 px-2 text-right num-mono text-ink-secondary">
                          <span className="text-bull">{row.winning_exits}</span> /{" "}
                          <span className="text-bear">{row.losing_exits}</span>
                        </td>
                        <td className="py-2.5 px-2 text-right num-mono text-ink-primary">
                          {formatINR(row.total_turnover)}
                        </td>
                        <td className="py-2.5 px-2 text-right num-mono text-warn">
                          {formatINR(row.total_charges)}
                        </td>
                        <td
                          className={cn(
                            "py-2.5 pl-2 text-right num-mono font-bold",
                            toNum(row.realized_net_pnl) >= 0
                              ? "text-bull"
                              : "text-bear"
                          )}
                        >
                          {formatSignedINR(row.realized_net_pnl)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
