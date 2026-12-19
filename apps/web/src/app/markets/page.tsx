"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Activity,
  CandlestickChart,
  Globe2,
  RefreshCw,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { ErrorBanner } from "@/components/ErrorBanner";
import { FreshnessBadge } from "@/components/FreshnessBadge";
import { GlobalStockSearch } from "@/components/GlobalStockSearch";
import { HelpTip } from "@/components/HelpTip";
import { CardGridSkeleton, TableSkeleton } from "@/components/Skeleton";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDateTimeIST, formatINR, formatPct, toNum } from "@/lib/format";
import type {
  MarketOverviewResponse,
  QuoteSnapshot,
  SymbolSearchItem,
} from "@/types/api";

const SECTOR_TABS = [
  "All",
  "Banking",
  "IT",
  "Energy",
  "Auto",
  "Pharma",
  "FMCG",
  "Metals",
  "Infrastructure",
  "Financial Services",
] as const;

export default function MarketsPage() {
  const [overview, setOverview] = useState<MarketOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  const [selectedSector, setSelectedSector] = useState<string>("All");
  const [sectorItems, setSectorItems] = useState<SymbolSearchItem[]>([]);
  const [sectorQuotes, setSectorQuotes] = useState<Record<string, QuoteSnapshot>>({});
  const [sectorLoading, setSectorLoading] = useState(false);

  const loadOverview = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await quantApi.getMarketOverview();
      setOverview(data);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  useEffect(() => {
    let cancelled = false;
    async function loadSector() {
      setSectorLoading(true);
      try {
        const q = selectedSector === "All" ? "" : selectedSector;
        const catalogMatches = await quantApi.searchSymbols(q, "NSE", 24, false);
        const filtered =
          selectedSector === "All"
            ? catalogMatches.slice(0, 18)
            : catalogMatches.filter(
                (it) =>
                  it.sector.toLowerCase().includes(selectedSector.toLowerCase()) ||
                  it.company_name.toLowerCase().includes(selectedSector.toLowerCase())
              );
        if (cancelled) return;
        setSectorItems(filtered);
        const symbols = filtered.map((f) => f.symbol).slice(0, 18);
        if (symbols.length > 0) {
          const quotes = await quantApi.getQuotesBatch(symbols, "NSE").catch(() => []);
          if (!cancelled) {
            const map: Record<string, QuoteSnapshot> = {};
            for (const qItem of quotes) {
              map[qItem.symbol] = qItem;
            }
            setSectorQuotes(map);
          }
        }
      } finally {
        if (!cancelled) setSectorLoading(false);
      }
    }
    void loadSector();
    return () => {
      cancelled = true;
    };
  }, [selectedSector]);

  const { gainers, losers } = useMemo(() => {
    const movers = [...(overview?.movers ?? [])];
    const sorted = movers.sort((a, b) => toNum(b.change_pct) - toNum(a.change_pct));
    return {
      gainers: sorted.filter((m) => toNum(m.change_pct) >= 0).slice(0, 6),
      losers: [...sorted]
        .reverse()
        .filter((m) => toNum(m.change_pct) < 0)
        .slice(0, 6),
    };
  }, [overview]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="flex flex-wrap items-center gap-2 text-base font-bold text-ink-primary">
            <Globe2 className="h-4 w-4 text-brand" />
            <span>Indian Market Overview (NSE / BSE)</span>
            <HelpTip topic="markets_indices" />
          </h1>
          <p className="text-[11px] text-ink-muted">
            Live &amp; delayed benchmark indices, NSE trading session status, liquid movers, and sector screener
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadOverview()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded border border-subtle bg-elevated px-3 py-1.5 text-xs font-medium text-ink-primary hover:border-brand/50"
        >
          <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
          Refresh Market Data
        </button>
      </div>

      {/* Session Status & Quick Global Search */}
      <div className="panel flex flex-wrap items-center justify-between gap-3 p-3.5">
        <div className="flex items-center gap-2.5 text-xs">
          <Activity
            className={cn(
              "h-4 w-4",
              overview?.market_status.is_open ? "text-bull" : "text-warn"
            )}
          />
          <div>
            <div className="flex flex-wrap items-center gap-1.5 font-semibold text-ink-primary">
              <span>
                NSE Session: {overview?.market_status.status ?? "CHECKING"} (
                {overview?.market_status.session_window ?? "09:15–15:30 IST"})
              </span>
              <HelpTip topic="markets_session_status" />
            </div>
            <div className="text-[11px] text-ink-muted">
              {overview?.market_status.reason ?? "Checking exchange market hours (Asia/Kolkata)..."}
              {overview?.generated_at && (
                <> · Updated IST {formatDateTimeIST(overview.generated_at)}</>
              )}
            </div>
          </div>
        </div>
        <div className="w-full sm:w-80">
          <GlobalStockSearch placeholder="Jump to any NSE/BSE chart..." />
        </div>
      </div>

      <ErrorBanner error={error} onRetry={loadOverview} />

      {loading && !overview ? (
        <div className="space-y-4">
          <CardGridSkeleton cards={5} />
          <TableSkeleton rows={5} />
        </div>
      ) : null}

      {/* Major Benchmark Indices Grid */}
      {overview && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {overview.indices.map((idx) => {
            const pct = toNum(idx.change_pct);
            return (
              <Link
                key={idx.symbol}
                href={`/desk?symbol=${encodeURIComponent(idx.symbol)}&exchange=${idx.exchange}`}
                className="panel p-4 transition hover:border-brand/50"
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-ink-primary">{idx.name}</span>
                  {idx.freshness_tier && (
                    <FreshnessBadge tier={idx.freshness_tier} compact />
                  )}
                </div>
                <div className="mt-0.5 font-mono text-[10px] text-ink-muted">
                  {idx.symbol} · {idx.exchange}
                </div>
                {idx.available && idx.last_price !== null && idx.last_price !== undefined ? (
                  <div className="mt-2">
                    <div className="num-mono text-lg font-bold text-ink-primary">
                      {Number(idx.last_price).toLocaleString("en-IN", {
                        maximumFractionDigits: 2,
                      })}
                    </div>
                    <div
                      className={cn(
                        "num-mono text-xs font-semibold",
                        pct >= 0 ? "text-bull" : "text-bear"
                      )}
                    >
                      {toNum(idx.change) >= 0 ? "+" : ""}
                      {toNum(idx.change).toFixed(2)} ({formatPct(idx.change_pct)})
                    </div>
                  </div>
                ) : (
                  <div className="mt-3 text-xs text-warn">
                    {idx.error || "Feed temporarily unavailable"}
                  </div>
                )}
              </Link>
            );
          })}
        </div>
      )}

      {/* Top Gainers & Losers */}
      {overview && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="panel p-4">
            <h2 className="mb-3 flex flex-wrap items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-bull">
              <TrendingUp className="h-4 w-4" />
              Liquid NIFTY Movers · Gainers
              <HelpTip topic="markets_movers" />
            </h2>
            {gainers.length === 0 ? (
              <p className="text-xs text-ink-muted">
                No advancing movers in this snapshot batch.
              </p>
            ) : (
              <div className="space-y-1.5">
                {gainers.map((q) => (
                  <Link
                    key={q.symbol}
                    href={`/desk?symbol=${q.symbol}&exchange=${q.exchange}`}
                    className="flex items-center justify-between rounded-md border border-subtle bg-elevated/50 px-3 py-2 text-xs hover:border-emerald-500/40"
                  >
                    <div>
                      <div className="font-mono font-bold text-ink-primary">{q.symbol}</div>
                      <div className="text-[10px] text-ink-muted">{q.company_name}</div>
                    </div>
                    <div className="text-right num-mono">
                      <div className="font-semibold text-ink-primary">
                        {formatINR(q.last_price)}
                      </div>
                      <div className="font-semibold text-bull">
                        {formatPct(q.change_pct)}
                      </div>
                    </div>
                  </Link>
                ))}
              </div>
            )}
          </div>

          <div className="panel p-4">
            <h2 className="mb-3 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-bear">
              <TrendingDown className="h-4 w-4" />
              Liquid NIFTY Movers · Decliners
            </h2>
            {losers.length === 0 ? (
              <p className="text-xs text-ink-muted">
                No declining movers in this snapshot batch.
              </p>
            ) : (
              <div className="space-y-1.5">
                {losers.map((q) => (
                  <Link
                    key={q.symbol}
                    href={`/desk?symbol=${q.symbol}&exchange=${q.exchange}`}
                    className="flex items-center justify-between rounded-md border border-subtle bg-elevated/50 px-3 py-2 text-xs hover:border-rose-500/40"
                  >
                    <div>
                      <div className="font-mono font-bold text-ink-primary">{q.symbol}</div>
                      <div className="text-[10px] text-ink-muted">{q.company_name}</div>
                    </div>
                    <div className="text-right num-mono">
                      <div className="font-semibold text-ink-primary">
                        {formatINR(q.last_price)}
                      </div>
                      <div className="font-semibold text-bear">
                        {formatPct(q.change_pct)}
                      </div>
                    </div>
                  </Link>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Sector Explorer */}
      <div className="panel p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex flex-wrap items-center gap-1 text-xs font-bold uppercase tracking-wider text-ink-primary">
            NSE Sector Explorer (150+ Stocks)
            <HelpTip topic="markets_sector_explorer" />
          </h2>
          {sectorLoading && (
            <span className="text-[11px] text-brand">Fetching sector quotes...</span>
          )}
        </div>

        <div className="flex flex-wrap gap-1.5">
          {SECTOR_TABS.map((sec) => (
            <button
              key={sec}
              type="button"
              onClick={() => setSelectedSector(sec)}
              className={cn(
                "rounded-md border px-2.5 py-1 text-[11px] font-medium transition",
                selectedSector === sec
                  ? "border-brand bg-brand/15 text-brand"
                  : "border-subtle bg-elevated text-ink-secondary hover:text-ink-primary"
              )}
            >
              {sec}
            </button>
          ))}
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-left text-xs">
            <thead>
              <tr className="border-b border-subtle text-[10px] uppercase tracking-wider text-ink-muted">
                <th className="py-2 pr-3">Symbol &amp; Company</th>
                <th className="py-2 px-2">Universe / Sector</th>
                <th className="py-2 px-2 text-right">Price</th>
                <th className="py-2 px-2 text-right">Change %</th>
                <th className="py-2 pl-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-subtle/60">
              {sectorItems.map((item) => {
                const q = sectorQuotes[item.symbol];
                return (
                  <tr key={item.symbol} className="hover:bg-elevated/40">
                    <td className="py-2 pr-3">
                      <div className="font-mono font-bold text-ink-primary">
                        {item.symbol}
                      </div>
                      <div className="text-[10px] text-ink-muted">
                        {item.company_name}
                      </div>
                    </td>
                    <td className="py-2 px-2 text-[11px] text-ink-secondary">
                      {item.index_universe || "NSE"} · {item.sector}
                    </td>
                    <td className="py-2 px-2 text-right num-mono font-semibold text-ink-primary">
                      {q ? formatINR(q.last_price) : "—"}
                    </td>
                    <td
                      className={cn(
                        "py-2 px-2 text-right num-mono font-semibold",
                        q && toNum(q.change_pct) >= 0 ? "text-bull" : "text-bear"
                      )}
                    >
                      {q ? formatPct(q.change_pct) : "—"}
                    </td>
                    <td className="py-2 pl-2 text-right">
                      <Link
                        href={`/desk?symbol=${encodeURIComponent(item.symbol)}&exchange=${item.exchange}`}
                        className="inline-flex items-center gap-1 rounded bg-brand/15 px-2.5 py-1 text-[10px] font-semibold text-brand hover:bg-brand/25"
                      >
                        <CandlestickChart className="h-3 w-3" />
                        Chart &amp; Trade
                      </Link>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
