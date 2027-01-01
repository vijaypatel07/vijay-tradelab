"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  Database,
  Filter,
  Loader2,
  RefreshCw,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { CopyTickerButton } from "@/components/CopyTickerButton";
import { HelpTipTrigger } from "@/components/HelpTip";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";

export type DeliveryTimeframe = "daily" | "weekly" | "monthly";
export type DeliverySignal = "ALL" | "ACCUMULATION" | "DISTRIBUTION" | "WEAK_MOVE";

export interface DeliveryScannerRow {
  symbol: string;
  companyName: string;
  sector: string;
  price: number;
  pricePct: number;
  totalVolume: number;
  deliveryVolume: number;
  intradayVolume: number;
  deliveryValueCr: number;
  deliveryPctDaily: number;
  deliveryPctWeekly: number;
  deliveryPctMonthly: number;
  deliverySurgeX: number;
  streakDays: number;
  signal: Exclude<DeliverySignal, "ALL">;
}

type DeliverySortKey =
  | "symbol"
  | "deliveryValueCr"
  | "deliveryPctDaily"
  | "deliveryPctWeekly"
  | "deliveryPctMonthly"
  | "deliverySurgeX"
  | "pricePct";

interface DeliveryScannerPanelProps {
  /** Real rows populated from NSE EOD Bhavcopy ingestion (never fabricated). */
  rows?: DeliveryScannerRow[];
  asOfDate?: string | null;
}

function fmtVol(v: number): string {
  if (!Number.isFinite(v) || v <= 0) return "—";
  if (v >= 1e7) return `${(v / 1e7).toFixed(2)} Cr`;
  if (v >= 1e5) return `${(v / 1e5).toFixed(2)} L`;
  if (v >= 1e3) return `${(v / 1e3).toFixed(1)} K`;
  return String(Math.round(v));
}

function signalMeta(sig: Exclude<DeliverySignal, "ALL">) {
  if (sig === "ACCUMULATION") {
    return {
      label: "Accumulation",
      cls: "border-emerald-500/40 bg-emerald-500/15 text-bull",
      Icon: TrendingUp,
    };
  }
  if (sig === "DISTRIBUTION") {
    return {
      label: "Distribution",
      cls: "border-rose-500/40 bg-rose-500/15 text-bear",
      Icon: TrendingDown,
    };
  }
  return {
    label: "Weak Move",
    cls: "border-amber-500/40 bg-amber-500/15 text-warn",
    Icon: Filter,
  };
}

export function DeliveryScannerPanel({
  rows: initialRows,
  asOfDate: initialAsOfDate = null,
}: DeliveryScannerPanelProps) {
  const [timeframe, setTimeframe] = useState<DeliveryTimeframe>("daily");
  const [fetchedRows, setFetchedRows] = useState<DeliveryScannerRow[]>(initialRows ?? []);
  const [asOfDate, setAsOfDate] = useState<string | null>(initialAsOfDate);
  const [sessionsAvailable, setSessionsAvailable] = useState<number>(0);
  const [loading, setLoading] = useState<boolean>(false);
  const [sourceLabel, setSourceLabel] = useState<string>("");
  const [minDelivPct, setMinDelivPct] = useState<number>(40);
  const [minTurnoverCr, setMinTurnoverCr] = useState<number>(5);
  const [signalFilter, setSignalFilter] = useState<DeliverySignal>("ALL");
  const [minStreak, setMinStreak] = useState<number>(0);
  const [sortKey, setSortKey] = useState<DeliverySortKey>("deliverySurgeX");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");

  const rows = initialRows && initialRows.length > 0 ? initialRows : fetchedRows;

  const loadDelivery = useCallback(
    async (tf: DeliveryTimeframe, signal?: AbortSignal) => {
      if (initialRows && initialRows.length > 0) return;
      setLoading(true);
      try {
        const res = await quantApi.getDeliveryScanner(tf, { signal, limit: 150 });
        if (signal?.aborted) return;
        setFetchedRows(res.rows ?? []);
        setAsOfDate(res.as_of_date ?? null);
        setSessionsAvailable(res.sessions_available ?? 0);
        setSourceLabel(res.source ?? "");
      } catch (err) {
        if ((err as { name?: string })?.name === "AbortError") return;
        if (!signal?.aborted) setFetchedRows([]);
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [initialRows]
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadDelivery(timeframe, controller.signal);
    return () => controller.abort();
  }, [timeframe, loadDelivery]);

  function handleSort(key: DeliverySortKey) {
    if (sortKey === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir(key === "symbol" ? "asc" : "desc");
    }
  }

  function renderSortIcon(key: DeliverySortKey) {
    if (sortKey !== key) {
      return <ArrowUpDown className="h-3 w-3 opacity-45" aria-hidden="true" />;
    }
    return sortDir === "asc" ? (
      <ArrowUp className="h-3 w-3 text-brand" aria-hidden="true" />
    ) : (
      <ArrowDown className="h-3 w-3 text-brand" aria-hidden="true" />
    );
  }

  const filtered = useMemo(() => {
    const activeDelivKey =
      timeframe === "weekly"
        ? "deliveryPctWeekly"
        : timeframe === "monthly"
          ? "deliveryPctMonthly"
          : "deliveryPctDaily";
    const dir = sortDir === "asc" ? 1 : -1;

    return rows
      .filter((r) => r[activeDelivKey] >= minDelivPct)
      .filter((r) => r.deliveryValueCr >= minTurnoverCr)
      .filter((r) => r.streakDays >= minStreak)
      .filter((r) => signalFilter === "ALL" || r.signal === signalFilter)
      .sort((a, b) => {
        if (sortKey === "symbol") return a.symbol.localeCompare(b.symbol) * dir;
        return (a[sortKey] - b[sortKey]) * dir;
      });
  }, [rows, timeframe, minDelivPct, minTurnoverCr, minStreak, signalFilter, sortKey, sortDir]);

  return (
    <div className="space-y-3">
      {/* Header & Quant Legend */}
      <div className="panel p-4 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <span className="ph-kicker">NSE EOD BHAVCOPY · DELIVERY ANALYTICS</span>
              <HelpTipTrigger
                title="%Delivery Quant Formula"
                body="Weekly/Monthly Delivery % = (Σ DELIV_QTY / Σ TTL_TRD_QNTY) × 100 (volume-weighted, never simple average). Intraday Vol = Total Vol − Delivery Vol. Delivery Value (₹ Cr) = (DELIV_QTY × Close) / 1e7. Relative Delivery Surge = Current Deliv % ÷ 20D Avg Deliv %. Accumulation = Price ↑ + High Deliv % + Vol Spike."
                ariaLabel="About Delivery % formula"
              />
            </div>
            <h2 className="mt-1 text-base font-extrabold text-ink-primary">
              %Delivery Volume Scanner (Daily · Weekly · Monthly)
            </h2>
            <p className="text-[11px] text-ink-muted">
              Separate genuine institutional accumulation from intraday noise across Daily (1D), Weekly (5D), and Monthly (20D) windows.
              {asOfDate ? ` · As of ${asOfDate}` : ""}
              {sessionsAvailable > 0 ? ` · ${sessionsAvailable} sessions` : ""}
              {sourceLabel ? ` · ${sourceLabel}` : ""}
            </p>
          </div>

          <div
            role="group"
            aria-label="Delivery timeframe"
            className="inline-flex items-center gap-0.5 rounded-lg border border-subtle bg-elevated p-0.5 text-xs"
          >
            {(["daily", "weekly", "monthly"] as const).map((tf) => (
              <button
                key={tf}
                type="button"
                aria-pressed={timeframe === tf}
                onClick={() => setTimeframe(tf)}
                className={cn(
                  "rounded-md px-3 py-1 text-[11px] font-semibold capitalize transition",
                  timeframe === tf
                    ? "bg-brand text-white"
                    : "text-ink-secondary hover:text-ink-primary"
                )}
              >
                {tf}
              </button>
            ))}
          </div>
        </div>

        {/* Price + Delivery Matrix Legend */}
        <div className="grid grid-cols-1 gap-2 border-t border-subtle pt-3 text-[11px] md:grid-cols-3">
          <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2">
            <div className="font-bold text-bull">Accumulation (Best for Swing)</div>
            <div className="text-ink-secondary">
              Price ↑ + High Delivery % + Volume Surge (≥ 1.5× 20D avg)
            </div>
          </div>
          <div className="rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2">
            <div className="font-bold text-bear">Distribution (Avoid Longs)</div>
            <div className="text-ink-secondary">
              Price ↓ + High Delivery % (sustained institutional selling)
            </div>
          </div>
          <div className="rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2">
            <div className="font-bold text-warn">Weak Move (Caution)</div>
            <div className="text-ink-secondary">
              Price ↑ + Low Delivery % (mostly intraday/operator churn)
            </div>
          </div>
        </div>

        {/* Filters */}
        <div className="grid grid-cols-2 gap-2 border-t border-subtle pt-3 sm:grid-cols-4">
          <label className="space-y-1 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            <span>Min Delivery %</span>
            <select
              value={minDelivPct}
              onChange={(e) => setMinDelivPct(Number(e.target.value))}
              className="input-terminal w-full px-2 py-1.5 text-xs normal-case"
            >
              <option value={0}>Any %</option>
              <option value={35}>≥ 35%</option>
              <option value={40}>≥ 40%</option>
              <option value={50}>≥ 50%</option>
              <option value={60}>≥ 60%</option>
            </select>
          </label>

          <label className="space-y-1 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            <span>Min Deliv Value</span>
            <select
              value={minTurnoverCr}
              onChange={(e) => setMinTurnoverCr(Number(e.target.value))}
              className="input-terminal w-full px-2 py-1.5 text-xs normal-case"
            >
              <option value={0}>Any</option>
              <option value={5}>≥ ₹5 Cr</option>
              <option value={10}>≥ ₹10 Cr</option>
              <option value={25}>≥ ₹25 Cr</option>
              <option value={50}>≥ ₹50 Cr</option>
            </select>
          </label>

          <label className="space-y-1 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            <span>Price + Deliv Matrix</span>
            <select
              value={signalFilter}
              onChange={(e) => setSignalFilter(e.target.value as DeliverySignal)}
              className="input-terminal w-full px-2 py-1.5 text-xs normal-case"
            >
              <option value="ALL">All Signals</option>
              <option value="ACCUMULATION">Accumulation</option>
              <option value="DISTRIBUTION">Distribution</option>
              <option value="WEAK_MOVE">Weak Move</option>
            </select>
          </label>

          <label className="space-y-1 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            <span>5D Streak Filter</span>
            <select
              value={minStreak}
              onChange={(e) => setMinStreak(Number(e.target.value))}
              className="input-terminal w-full px-2 py-1.5 text-xs normal-case"
            >
              <option value={0}>Any Streak</option>
              <option value={2}>≥ 2 of 5 days</option>
              <option value={3}>≥ 3 of 5 days</option>
              <option value={4}>≥ 4 of 5 days</option>
            </select>
          </label>
        </div>
      </div>

      {/* Results Table or Honest Empty State */}
      <div className="panel overflow-hidden p-4">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[880px] text-left text-xs">
            <thead>
              <tr className="border-b border-subtle text-[10px] font-bold uppercase tracking-wider text-ink-muted">
                <th className="py-2 pr-3">
                  <button
                    type="button"
                    onClick={() => handleSort("symbol")}
                    className={cn(
                      "inline-flex items-center gap-1 uppercase hover:text-ink-primary",
                      sortKey === "symbol" && "text-ink-primary"
                    )}
                  >
                    Stock {renderSortIcon("symbol")}
                  </button>
                </th>
                <th className="py-2 px-2 text-right">
                  <button
                    type="button"
                    onClick={() => handleSort("pricePct")}
                    className={cn(
                      "inline-flex items-center gap-1 uppercase hover:text-ink-primary",
                      sortKey === "pricePct" && "text-ink-primary"
                    )}
                  >
                    Price % {renderSortIcon("pricePct")}
                  </button>
                </th>
                <th className="py-2 px-2 text-right">Total Vol</th>
                <th className="py-2 px-2 text-right">Deliv Vol</th>
                <th className="py-2 px-2 text-right">Intraday Vol</th>
                <th className="py-2 px-2 text-right">
                  <button
                    type="button"
                    onClick={() => handleSort("deliveryValueCr")}
                    className={cn(
                      "inline-flex items-center gap-1 uppercase hover:text-ink-primary",
                      sortKey === "deliveryValueCr" && "text-ink-primary"
                    )}
                  >
                    Deliv ₹Cr {renderSortIcon("deliveryValueCr")}
                  </button>
                </th>
                <th className="py-2 px-2 text-right">
                  <button
                    type="button"
                    onClick={() => handleSort("deliveryPctDaily")}
                    className={cn(
                      "inline-flex items-center gap-1 uppercase hover:text-ink-primary",
                      sortKey === "deliveryPctDaily" && "text-ink-primary"
                    )}
                  >
                    D % {renderSortIcon("deliveryPctDaily")}
                  </button>
                </th>
                <th className="py-2 px-2 text-right">
                  <button
                    type="button"
                    onClick={() => handleSort("deliveryPctWeekly")}
                    className={cn(
                      "inline-flex items-center gap-1 uppercase hover:text-ink-primary",
                      sortKey === "deliveryPctWeekly" && "text-ink-primary"
                    )}
                  >
                    W % {renderSortIcon("deliveryPctWeekly")}
                  </button>
                </th>
                <th className="py-2 px-2 text-right">
                  <button
                    type="button"
                    onClick={() => handleSort("deliveryPctMonthly")}
                    className={cn(
                      "inline-flex items-center gap-1 uppercase hover:text-ink-primary",
                      sortKey === "deliveryPctMonthly" && "text-ink-primary"
                    )}
                  >
                    M % {renderSortIcon("deliveryPctMonthly")}
                  </button>
                </th>
                <th className="py-2 px-2 text-right">
                  <button
                    type="button"
                    onClick={() => handleSort("deliverySurgeX")}
                    className={cn(
                      "inline-flex items-center gap-1 uppercase hover:text-ink-primary",
                      sortKey === "deliverySurgeX" && "text-ink-primary"
                    )}
                  >
                    Surge {renderSortIcon("deliverySurgeX")}
                  </button>
                </th>
                <th className="py-2 pl-2 text-right">Signal</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-subtle/70">
              {filtered.map((row) => {
                const meta = signalMeta(row.signal);
                const Icon = meta.Icon;
                return (
                  <tr key={row.symbol} className="hover:bg-elevated/40">
                    <td className="py-2.5 pr-3">
                      <div className="flex items-center gap-1">
                        <span className="font-mono font-bold text-ink-primary">
                          {row.symbol}
                        </span>
                        <CopyTickerButton symbol={row.symbol} />
                      </div>
                      <div className="max-w-[180px] truncate text-[10px] text-ink-muted">
                        {row.companyName} · {row.sector}
                      </div>
                    </td>
                    <td
                      className={cn(
                        "num-mono py-2.5 px-2 text-right font-semibold",
                        row.pricePct >= 0 ? "text-bull" : "text-bear"
                      )}
                    >
                      {row.pricePct >= 0 ? "+" : ""}
                      {row.pricePct.toFixed(2)}%
                    </td>
                    <td className="num-mono py-2.5 px-2 text-right text-ink-secondary">
                      {fmtVol(row.totalVolume)}
                    </td>
                    <td className="num-mono py-2.5 px-2 text-right text-ink-primary font-semibold">
                      {fmtVol(row.deliveryVolume)}
                    </td>
                    <td className="num-mono py-2.5 px-2 text-right text-ink-muted">
                      {fmtVol(row.intradayVolume)}
                    </td>
                    <td className="num-mono py-2.5 px-2 text-right text-ink-primary">
                      ₹{row.deliveryValueCr.toFixed(1)}
                    </td>
                    <td className="num-mono py-2.5 px-2 text-right font-semibold text-ink-primary">
                      {row.deliveryPctDaily.toFixed(1)}%
                    </td>
                    <td className="num-mono py-2.5 px-2 text-right font-semibold text-ink-secondary">
                      {row.deliveryPctWeekly.toFixed(1)}%
                    </td>
                    <td className="num-mono py-2.5 px-2 text-right font-semibold text-ink-secondary">
                      {row.deliveryPctMonthly.toFixed(1)}%
                    </td>
                    <td className="num-mono py-2.5 px-2 text-right font-bold text-brand">
                      {row.deliverySurgeX.toFixed(2)}×
                    </td>
                    <td className="py-2.5 pl-2 text-right">
                      <span
                        className={cn(
                          "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-bold whitespace-nowrap",
                          meta.cls
                        )}
                      >
                        <Icon className="h-3 w-3" aria-hidden="true" />
                        {meta.label}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {filtered.length === 0 && (
          <div className="mt-3 flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-subtle bg-elevated/30 px-6 py-8 text-center">
            {loading ? (
              <>
                <Loader2 className="h-5 w-5 animate-spin text-brand" aria-hidden="true" />
                <div className="text-xs font-bold text-ink-primary">
                  Fetching NSE EOD Bhavcopy delivery data…
                </div>
                <p className="max-w-md text-[11px] text-ink-muted">
                  Loading Daily (1D), Weekly (5D), and Monthly (20D) weighted delivery percentages.
                </p>
              </>
            ) : (
              <>
                <Database className="h-5 w-5 text-brand" aria-hidden="true" />
                <div className="text-xs font-bold text-ink-primary">
                  {rows.length === 0
                    ? "NSE EOD Bhavcopy delivery data temporarily unavailable"
                    : "No stocks match your current filters"}
                </div>
                <p className="max-w-lg text-[11px] leading-relaxed text-ink-muted">
                  {rows.length === 0
                    ? "No fabricated values are shown. Retry to fetch the latest NSE EOD Bhavcopy (sec_bhavdata_full_DDMMYYYY.csv) or ensure the daily backend sync is running."
                    : "Try lowering Min Delivery %, Min Deliv Value, or changing the Price + Delivery Matrix filter."}
                </p>
                {rows.length === 0 && (
                  <button
                    type="button"
                    onClick={() => void loadDelivery(timeframe)}
                    className="mt-1 inline-flex items-center gap-1.5 rounded-md bg-brand px-3 py-1.5 text-xs font-bold text-white hover:opacity-90"
                  >
                    <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                    Retry fetch
                  </button>
                )}
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
