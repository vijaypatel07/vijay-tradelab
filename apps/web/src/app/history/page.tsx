"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Calendar,
  CandlestickChart,
  Download,
  Filter,
  History,
  Printer,
  RefreshCw,
} from "lucide-react";
import { ErrorBanner } from "@/components/ErrorBanner";
import { FreshnessBadge, SegmentBadge, SideBadge } from "@/components/FreshnessBadge";
import { CardGridSkeleton, TableSkeleton } from "@/components/Skeleton";
import { useWorkspace } from "@/context/WorkspaceContext";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import {
  downloadCSV,
  formatDateTimeIST,
  formatINR,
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
    "executed_at" | "realized_net_pnl" | "execution_price" | "quantity"
  >("executed_at");
  const [sortDir, setSortDir] = useState<"desc" | "asc">("desc");
  const [viewTab, setViewTab] = useState<"ALL" | "MONTHLY" | "YEARLY">("ALL");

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

  function handleExportCsv() {
    if (!data) return;
    downloadCSV(
      `vijay_tradelab_history_${activePortfolio?.name ?? "portfolio"}.csv`,
      [
        "Trade ID",
        "Date (IST)",
        "Symbol",
        "Company",
        "Exchange",
        "Segment",
        "Side",
        "Order Type",
        "Quantity",
        "Execution Price (INR)",
        "Charges (INR)",
        "Realized Net PnL (INR)",
        "Holding Target (Months)",
        "Strategy",
        "Data Source",
        "Simulation Tag",
      ],
      data.trades.map((t: TradeHistoryItem) => [
        t.trade_id,
        formatDateTimeIST(t.executed_at, { includeSeconds: true }),
        t.symbol,
        t.stock_name,
        t.exchange,
        t.segment,
        t.side,
        t.order_type,
        t.quantity,
        t.execution_price,
        t.charges,
        t.realized_net_pnl,
        t.intended_holding_months ?? "",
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
            Permanent Multi-Year Trade History
          </h1>
          <p className="text-[11px] text-ink-muted">
            Immutable virtual execution archive preserved permanently across resets, months &amp; years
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
          <button
            type="button"
            onClick={() => window.print()}
            className="inline-flex items-center gap-1.5 rounded border border-subtle bg-elevated px-3 py-1.5 text-xs font-medium text-ink-primary hover:border-brand/50"
          >
            <Printer className="h-3.5 w-3.5" />
            Print Report
          </button>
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
            value={symbolFilter}
            onChange={(e) => setSymbolFilter(e.target.value)}
            placeholder="Stock symbol (e.g. TCS)..."
            className="input-terminal px-2.5 py-1.5 text-xs"
          />
          <select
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
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="input-terminal px-2.5 py-1.5 text-xs"
          />
          <input
            type="date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            className="input-terminal px-2.5 py-1.5 text-xs"
          />
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
            className="input-terminal px-2.5 py-1.5 text-xs"
          >
            <option value="executed_at">Sort: Execution Date</option>
            <option value="realized_net_pnl">Sort: Net P&amp;L</option>
            <option value="execution_price">Sort: Fill Price</option>
            <option value="quantity">Sort: Quantity</option>
          </select>
          <select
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
          <CardGridSkeleton cards={3} />
          <TableSkeleton rows={6} />
        </div>
      ) : data && (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="panel p-3.5">
              <div className="text-[11px] text-ink-muted">Permanent Executions</div>
              <div className="mt-1 num-mono text-xl font-bold text-ink-primary">
                {data.total_count}
              </div>
              <div className="text-[10px] text-ink-muted">
                All recorded PAPER TRADE fills
              </div>
            </div>
            <div className="panel p-3.5">
              <div className="text-[11px] text-ink-muted">Cumulative Realized Net P&amp;L</div>
              <div
                className={cn(
                  "mt-1 num-mono text-xl font-bold",
                  toNum(data.total_realized_pnl) >= 0 ? "text-emerald-400" : "text-rose-400"
                )}
              >
                {formatSignedINR(data.total_realized_pnl)}
              </div>
              <div className="text-[10px] text-ink-muted">After statutory fees &amp; slippage</div>
            </div>
            <div className="panel p-3.5">
              <div className="text-[11px] text-ink-muted">Total Statutory Fees Paid</div>
              <div className="mt-1 num-mono text-xl font-bold text-amber-400">
                {formatINR(data.total_charges)}
              </div>
              <div className="text-[10px] text-ink-muted">STT, brokerage, exchange &amp; GST</div>
            </div>
          </div>

          {/* Sub-View Tabs: All Trades | Monthly | Yearly */}
          <div className="no-print flex items-center gap-1.5">
            {[
              { id: "ALL", label: `All Executions (${data.total_count})` },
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
          </div>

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
                  <table className="w-full min-w-[900px] text-left text-xs">
                    <thead>
                      <tr className="border-b border-subtle text-[10px] uppercase tracking-wider text-ink-muted">
                        <th className="py-2 pr-2">Date / Time (IST)</th>
                        <th className="py-2 px-2">Stock</th>
                        <th className="py-2 px-2">Side / Type</th>
                        <th className="py-2 px-2 text-right">Qty</th>
                        <th className="py-2 px-2 text-right">Fill Price</th>
                        <th className="py-2 px-2 text-right">Charges</th>
                        <th className="py-2 px-2 text-right">Realized Net P&amp;L</th>
                        <th className="py-2 px-2">Strategy / Goal</th>
                        <th className="py-2 pl-2 text-right">Provenance</th>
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
                              href={`/desk?symbol=${encodeURIComponent(t.symbol)}&exchange=${t.exchange}`}
                              className="inline-flex items-center gap-1 font-mono font-bold text-brand hover:underline"
                            >
                              {t.symbol}
                              <CandlestickChart className="h-3 w-3" />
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
                          <td className="py-2.5 px-2 text-right num-mono font-semibold text-ink-primary">
                            {formatINR(t.execution_price)}
                          </td>
                          <td className="py-2.5 px-2 text-right num-mono text-amber-400">
                            {formatINR(t.charges)}
                          </td>
                          <td
                            className={cn(
                              "py-2.5 px-2 text-right num-mono font-bold",
                              t.side === "BUY"
                                ? "text-ink-muted"
                                : toNum(t.realized_net_pnl) >= 0
                                  ? "text-emerald-400"
                                  : "text-rose-400"
                            )}
                          >
                            {t.side === "SELL" ? formatSignedINR(t.realized_net_pnl) : "—"}
                          </td>
                          <td className="py-2.5 px-2 text-[11px]">
                            <div className="text-ink-primary">
                              {t.strategy_name || "Discretionary"}
                            </div>
                            <div className="text-[10px] text-ink-muted">
                              {t.intended_holding_months ? `${t.intended_holding_months}m goal` : ""}
                              {t.notes ? ` · ${t.notes.slice(0, 40)}` : ""}
                            </div>
                          </td>
                          <td className="py-2.5 pl-2 text-right">
                            <div className="inline-flex items-center gap-1">
                              <span className="rounded bg-canvas px-1.5 py-0.5 font-mono text-[9px] text-ink-muted">
                                {t.simulation_label}
                              </span>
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
                      <th className="py-2 px-2 text-right">Turnover</th>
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
                          <span className="text-emerald-400">{row.winning_exits}</span> /{" "}
                          <span className="text-rose-400">{row.losing_exits}</span>
                        </td>
                        <td className="py-2.5 px-2 text-right num-mono text-ink-primary">
                          {formatINR(row.total_turnover)}
                        </td>
                        <td className="py-2.5 px-2 text-right num-mono text-amber-400">
                          {formatINR(row.total_charges)}
                        </td>
                        <td
                          className={cn(
                            "py-2.5 pl-2 text-right num-mono font-bold",
                            toNum(row.realized_net_pnl) >= 0
                              ? "text-emerald-400"
                              : "text-rose-400"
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
