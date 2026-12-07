"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Briefcase,
  CandlestickChart,
  Clock,
  Layers,
  RefreshCw,
  Target,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { ErrorBanner } from "@/components/ErrorBanner";
import { FreshnessBadge, SegmentBadge } from "@/components/FreshnessBadge";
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
  toNum,
} from "@/lib/format";
import type { PortfolioWorkspaceResponse, PositionView } from "@/types/api";

export default function PortfolioPage() {
  const { activePortfolioId, activePortfolio } = useWorkspace();
  const [workspace, setWorkspace] = useState<PortfolioWorkspaceResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  const loadPortfolio = useCallback(async () => {
    if (!activePortfolioId) {
      setWorkspace(null);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await quantApi.getPortfolioSummary(activePortfolioId);
      setWorkspace(res);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [activePortfolioId]);

  useEffect(() => {
    void loadPortfolio();
  }, [loadPortfolio]);

  const summary = workspace?.summary ?? activePortfolio;
  const positions = useMemo(
    () => workspace?.positions ?? [],
    [workspace?.positions]
  );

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

    const sectorAllocation = Array.from(sectorMap.entries())
      .map(([sector, mv]) => ({
        sector,
        mv,
        pct: totalMv > 0 ? (mv / totalMv) * 100 : 0,
      }))
      .sort((a, b) => b.mv - a.mv);

    return { sectorAllocation, bestPos: best, worstPos: worst };
  }, [positions]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="flex items-center gap-2 text-base font-bold text-ink-primary">
            <Briefcase className="h-4 w-4 text-brand" />
            Portfolio &amp; Investment Thesis Tracker
          </h1>
          <p className="text-[11px] text-ink-muted">
            Positional holdings breakdown, sector concentration, best/worst stocks, and holding duration progress
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void loadPortfolio()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded border border-subtle bg-elevated px-3 py-1.5 text-xs font-medium text-ink-primary hover:border-brand/50"
          >
            <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
            Refresh MTM
          </button>
          <Link
            href="/holdings"
            className="inline-flex items-center gap-1.5 rounded border border-subtle bg-elevated px-3 py-1.5 text-xs font-medium text-brand hover:border-brand/50"
          >
            My Holdings →
          </Link>
          <Link
            href="/history"
            className="inline-flex items-center gap-1.5 rounded border border-subtle bg-elevated px-3 py-1.5 text-xs font-medium text-brand hover:border-brand/50"
          >
            Permanent Trade History →
          </Link>
        </div>
      </div>

      <ErrorBanner error={error} onRetry={loadPortfolio} />

      {loading && !workspace ? (
        <div className="space-y-4">
          <CardGridSkeleton cards={4} />
          <TableSkeleton rows={5} />
        </div>
      ) : null}

      {summary && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="panel p-3.5">
            <div className="text-[11px] text-ink-muted">Net Portfolio Value</div>
            <div className="mt-1 num-mono text-xl font-bold text-ink-primary">
              {formatINR(summary.net_equity)}
            </div>
            <div className="mt-1 text-[11px] text-ink-muted">
              Initial: {formatINR(summary.initial_capital)} ·{" "}
              <span
                className={cn(
                  "num-mono font-semibold",
                  toNum(summary.net_return_pct) >= 0 ? "text-emerald-400" : "text-rose-400"
                )}
              >
                {formatPct(summary.net_return_pct)}
              </span>
            </div>
          </div>

          <div className="panel p-3.5">
            <div className="text-[11px] text-ink-muted">Invested vs Cash</div>
            <div className="mt-1 num-mono text-xl font-bold text-ink-primary">
              {formatINR(summary.market_value)}
            </div>
            <div className="mt-1 num-mono text-[11px] text-emerald-400">
              Available Cash: {formatINR(summary.cash_balance)}
            </div>
          </div>

          <div className="panel p-3.5">
            <div className="text-[11px] text-ink-muted">Unrealized / Realized P&amp;L</div>
            <div
              className={cn(
                "mt-1 num-mono text-xl font-bold",
                toNum(summary.unrealized_pnl) >= 0 ? "text-emerald-400" : "text-rose-400"
              )}
            >
              {formatSignedINR(summary.unrealized_pnl)}
            </div>
            <div className="mt-1 num-mono text-[11px] text-ink-muted">
              Realized Net: {formatSignedINR(summary.realized_pnl)}
            </div>
          </div>

          <div className="panel p-3.5">
            <div className="text-[11px] text-ink-muted">Best / Weakest Open Stock</div>
            {bestPos ? (
              <div className="mt-1 space-y-1 text-xs">
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-1 font-mono font-bold text-emerald-400">
                    <TrendingUp className="h-3 w-3" /> {bestPos.symbol}
                  </span>
                  <span className="num-mono text-emerald-400">
                    {formatSignedINR(bestPos.unrealized_pnl)}
                  </span>
                </div>
                {worstPos && worstPos.id !== bestPos.id && (
                  <div className="flex items-center justify-between">
                    <span className="flex items-center gap-1 font-mono font-bold text-rose-400">
                      <TrendingDown className="h-3 w-3" /> {worstPos.symbol}
                    </span>
                    <span className="num-mono text-rose-400">
                      {formatSignedINR(worstPos.unrealized_pnl)}
                    </span>
                  </div>
                )}
              </div>
            ) : (
              <div className="mt-2 text-xs text-ink-muted">No open holdings</div>
            )}
          </div>
        </div>
      )}

      {/* Sector & Allocation Visualization */}
      {positions.length > 0 && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="panel p-4 space-y-3">
            <h2 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-ink-primary">
              <Layers className="h-4 w-4 text-brand" />
              Stock Weight Allocation
            </h2>
            <div className="space-y-2.5">
              {[...positions]
                .sort((a, b) => toNum(b.market_value) - toNum(a.market_value))
                .map((pos) => {
                  const totalMv = toNum(summary?.market_value, 1);
                  const wPct = totalMv > 0 ? (toNum(pos.market_value) / totalMv) * 100 : 0;
                  return (
                    <div key={pos.id} className="space-y-1">
                      <div className="flex justify-between text-xs">
                        <span className="font-mono font-semibold text-ink-primary">
                          {pos.symbol}{" "}
                          <span className="text-[10px] font-normal text-ink-muted">
                            ({toNum(pos.quantity)} sh)
                          </span>
                        </span>
                        <span className="num-mono text-ink-secondary">
                          {formatINR(pos.market_value)} ({wPct.toFixed(1)}%)
                        </span>
                      </div>
                      <div className="h-1.5 w-full rounded-full bg-elevated">
                        <div
                          className="h-1.5 rounded-full bg-brand"
                          style={{ width: `${Math.min(100, wPct)}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
            </div>
          </div>

          <div className="panel p-4 space-y-3">
            <h2 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-ink-primary">
              <Target className="h-4 w-4 text-emerald-400" />
              Sector Diversification
            </h2>
            <div className="space-y-2.5">
              {sectorAllocation.map((row) => (
                <div key={row.sector} className="space-y-1">
                  <div className="flex justify-between text-xs">
                    <span className="font-medium text-ink-primary">{row.sector}</span>
                    <span className="num-mono text-ink-secondary">
                      {formatINR(row.mv)} ({row.pct.toFixed(1)}%)
                    </span>
                  </div>
                  <div className="h-1.5 w-full rounded-full bg-elevated">
                    <div
                      className="h-1.5 rounded-full bg-emerald-400"
                      style={{ width: `${Math.min(100, row.pct)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* My Investment Thesis & Holding Horizon Tracker Cards */}
      <div className="panel p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-ink-primary">
            <Clock className="h-4 w-4 text-brand" />
            My Investment Thesis &amp; Duration Tracker ({positions.length})
          </h2>
          <Link href="/desk" className="text-xs font-semibold text-brand hover:underline">
            + Add Positional Entry
          </Link>
        </div>

        {positions.length === 0 ? (
          <div className="rounded-lg border border-dashed border-subtle p-8 text-center text-xs text-ink-muted">
            No active positional holdings. Head to{" "}
            <Link href="/desk" className="text-brand underline">
              Trade Terminal
            </Link>{" "}
            to enter a 2–15 month swing or positional thesis.
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {positions.map((pos) => {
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
                          href={`/desk?symbol=${pos.symbol}&exchange=${pos.exchange}`}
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
                          unrl >= 0 ? "text-emerald-400" : "text-rose-400"
                        )}
                      >
                        {formatSignedINR(pos.unrealized_pnl)}
                      </div>
                      <div
                        className={cn(
                          "text-[11px]",
                          unrl >= 0 ? "text-emerald-400" : "text-rose-400"
                        )}
                      >
                        {formatPct(pos.unrealized_pct)}
                      </div>
                    </div>
                  </div>

                  {/* Numbers Grid */}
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

                  {/* Duration Progress */}
                  <div className="space-y-1">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="font-medium text-ink-primary">
                        Held: {dur.heldLabel}
                        {pos.opened_at ? ` (since ${formatDateTimeIST(pos.opened_at, { dateOnly: true })})` : ""}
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

                  {/* Thesis */}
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
                      href={`/desk?symbol=${pos.symbol}&exchange=${pos.exchange}`}
                      className="inline-flex items-center gap-1 rounded border border-subtle bg-canvas px-2.5 py-1 text-ink-primary hover:border-brand/50"
                    >
                      <CandlestickChart className="h-3 w-3 text-brand" />
                      View Chart
                    </Link>
                    <Link
                      href={`/desk?symbol=${pos.symbol}&exchange=${pos.exchange}&side=SELL`}
                      className="rounded bg-rose-500/15 px-3 py-1 font-semibold text-rose-400 hover:bg-rose-500/25"
                    >
                      Partial / Full Exit
                    </Link>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
