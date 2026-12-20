"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  LineChart,
  Loader2,
  Play,
  RefreshCw,
  Search,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import { ErrorBanner } from "@/components/ErrorBanner";
import { StockAIReport } from "@/components/StockAIReport";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatINR } from "@/lib/format";
import type {
  Exchange,
  Sp1ScreenerHit,
  Sp1ScreenerMode,
  Sp1ScreenerResponse,
} from "@/types/api";

function horizonBadgeClass(h: Sp1ScreenerHit["primary_horizon"]): string {
  if (h === "BOTH") {
    return "border-emerald-500/40 bg-emerald-500/15 text-bull";
  }
  if (h === "POSITIONAL") {
    return "border-sky-500/40 bg-sky-500/15 text-sky-700 dark:text-sky-300";
  }
  return "border-amber-500/40 bg-amber-500/15 text-warn";
}

export function Sp1ScreenerPanel() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialSym = (searchParams.get("symbol") || "").trim().toUpperCase();
  const initialExch: Exchange = searchParams.get("exchange") === "BSE" ? "BSE" : "NSE";

  const [mode, setMode] = useState<Sp1ScreenerMode>("both");
  const [minScore, setMinScore] = useState<number>(70);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [data, setData] = useState<Sp1ScreenerResponse | null>(null);

  const [filterText, setFilterText] = useState("");
  const [sectorFilter, setSectorFilter] = useState("ALL");

  const [selectedSymbol, setSelectedSymbol] = useState<string>(initialSym);
  const [selectedExchange, setSelectedExchange] = useState<Exchange>(initialExch);
  const [manualSymbol, setManualSymbol] = useState<string>(initialSym);
  const detailRef = useRef<HTMLDivElement>(null);

  const runScreener = useCallback(
    async (targetMode: Sp1ScreenerMode = mode, targetMin: number = minScore) => {
      setLoading(true);
      setError(null);
      try {
        const res = await quantApi.runSp1Screener({
          mode: targetMode,
          min_score: targetMin,
          limit: 150,
        });
        setData(res);
      } catch (err) {
        setError(err);
      } finally {
        setLoading(false);
      }
    },
    [mode, minScore]
  );

  // Sync URL symbol if navigated with ?symbol=...
  useEffect(() => {
    if (initialSym) {
      setSelectedSymbol(initialSym);
      setManualSymbol(initialSym);
      setSelectedExchange(initialExch);
    }
  }, [initialSym, initialExch]);

  const selectStock = useCallback(
    (sym: string, exch: Exchange = "NSE") => {
      const clean = sym.trim().toUpperCase().replace(/\.(NS|BO)$/i, "");
      if (!clean) return;
      setSelectedSymbol(clean);
      setSelectedExchange(exch);
      setManualSymbol(clean);
      router.replace(`/sp1?symbol=${encodeURIComponent(clean)}&exchange=${exch}`, {
        scroll: false,
      });
      requestAnimationFrame(() => {
        detailRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    },
    [router]
  );

  const sectors = useMemo(() => {
    const s = new Set<string>();
    for (const item of data?.items ?? []) {
      if (item.industry) s.add(item.industry);
    }
    return ["ALL", ...Array.from(s).sort()];
  }, [data]);

  const filteredItems = useMemo(() => {
    const q = filterText.trim().toLowerCase();
    return (data?.items ?? []).filter((item) => {
      if (sectorFilter !== "ALL" && item.industry !== sectorFilter) return false;
      if (!q) return true;
      return (
        item.symbol.toLowerCase().includes(q) ||
        item.company_name.toLowerCase().includes(q) ||
        item.industry.toLowerCase().includes(q)
      );
    });
  }, [data, filterText, sectorFilter]);

  const selectedHit = useMemo(
    () => (data?.items ?? []).find((x) => x.symbol === selectedSymbol) ?? null,
    [data, selectedSymbol]
  );

  return (
    <div className="space-y-3">
      {/* Header & Screener Controls */}
      <div className="panel p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-brand" />
              <h1 className="text-base font-bold text-ink-primary">
                S&amp;P1 · AI Stock Analyst Screener
              </h1>
            </div>
            <p className="mt-0.5 text-xs text-ink-muted">
              Scan Nifty 500 for S&amp;P1 BUY signals (Swing &amp; Positional). Click any stock to load its complete live info &amp; AI report.
            </p>
          </div>

          <div className="inline-flex rounded border border-subtle bg-elevated p-0.5 text-[11px] font-semibold">
            <Link
              href={`/sp1${selectedSymbol ? `?symbol=${encodeURIComponent(selectedSymbol)}&exchange=${selectedExchange}` : ""}`}
              className="rounded bg-brand px-2.5 py-1 text-slate-950"
            >
              S&amp;P1
            </Link>
            <Link
              href={`/sp2${selectedSymbol ? `?symbol=${encodeURIComponent(selectedSymbol)}&exchange=${selectedExchange}` : ""}`}
              className="rounded px-2.5 py-1 text-ink-secondary hover:text-ink-primary"
            >
              S&amp;P2
            </Link>
          </div>
        </div>

        <div className="flex flex-wrap items-end justify-between gap-3 border-t border-subtle pt-3">
          <div className="flex flex-wrap items-end gap-2.5">
            <div>
              <label className="mb-1 block text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                Horizon
              </label>
              <div className="inline-flex rounded-md border border-subtle bg-elevated p-0.5 text-xs font-semibold">
                {(
                  [
                    ["both", "Both"],
                    ["positional", "Positional"],
                    ["swing", "Swing"],
                  ] as Array<[Sp1ScreenerMode, string]>
                ).map(([val, lbl]) => (
                  <button
                    key={val}
                    type="button"
                    onClick={() => setMode(val)}
                    className={cn(
                      "rounded px-3 py-1 transition",
                      mode === val
                        ? "bg-brand text-slate-950"
                        : "text-ink-secondary hover:text-ink-primary"
                    )}
                  >
                    {lbl}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label
                htmlFor="sp1-min-score"
                className="mb-1 block text-[10px] font-semibold uppercase tracking-wider text-ink-muted"
              >
                Min Score
              </label>
              <input
                id="sp1-min-score"
                type="number"
                min={50}
                max={95}
                step={1}
                value={minScore}
                onChange={(e) => setMinScore(Math.min(95, Math.max(50, Number(e.target.value) || 70)))}
                className="input-terminal w-20 py-1.5 font-mono text-xs"
              />
            </div>

            <button
              type="button"
              onClick={() => void runScreener(mode, minScore)}
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-md bg-emerald-500 px-4 py-1.5 text-xs font-bold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-60"
            >
              {loading ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : data ? (
                <RefreshCw className="h-3.5 w-3.5" />
              ) : (
                <Play className="h-3.5 w-3.5" />
              )}
              {loading ? "Scanning Nifty 500..." : data ? "Re-run Screener" : "Run Screener"}
            </button>
          </div>

          {/* Direct single-stock lookup */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (manualSymbol.trim()) selectStock(manualSymbol, "NSE");
            }}
            className="flex items-center gap-1.5"
          >
            <div className="relative">
              <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted" />
              <input
                type="text"
                value={manualSymbol}
                onChange={(e) => setManualSymbol(e.target.value.toUpperCase())}
                placeholder="Inspect symbol..."
                aria-label="Inspect stock symbol"
                className="input-terminal w-36 py-1.5 pl-7 pr-2 font-mono text-xs"
              />
            </div>
            <button
              type="submit"
              className="rounded border border-brand/50 bg-brand/15 px-3 py-1.5 text-xs font-semibold text-brand hover:bg-brand/25"
            >
              Open Info
            </button>
          </form>
        </div>
      </div>

      <ErrorBanner error={error} onRetry={() => void runScreener(mode, minScore)} />

      {/* Summary KPIs */}
      {data && (
        <div className="grid grid-cols-2 gap-2 md:grid-cols-5">
          <div className="panel p-3">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
              As Of Session
            </div>
            <div className="mt-1 font-mono text-sm font-bold text-ink-primary">
              {data.as_of_session || "—"}
            </div>
          </div>
          <div className="panel p-3">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
              Scanned
            </div>
            <div className="mt-1 font-mono text-sm font-bold text-ink-primary">
              {data.scanned_count} / {data.universe_size}
            </div>
          </div>
          <div className="panel p-3">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
              BUY Signals
            </div>
            <div className="mt-1 font-mono text-sm font-bold text-bull">
              {data.buy_count}
            </div>
          </div>
          <div className="panel p-3">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
              Positional / Swing
            </div>
            <div className="mt-1 font-mono text-sm font-bold text-ink-primary">
              {data.positional_buy_count} / {data.swing_buy_count}
            </div>
          </div>
          <div className="panel p-3">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
              Both Horizons
            </div>
            <div className="mt-1 font-mono text-sm font-bold text-brand">
              {data.both_buy_count}
            </div>
          </div>
        </div>
      )}

      {/* Results Table */}
      <div className="panel p-3.5 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <TrendingUp className="h-4 w-4 text-bull" />
            <h2 className="text-sm font-bold text-ink-primary">
              BUY Signal Stocks
              {data ? ` (${filteredItems.length})` : ""}
            </h2>
          </div>

          {data && data.items.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted" />
                <input
                  type="text"
                  value={filterText}
                  onChange={(e) => setFilterText(e.target.value)}
                  placeholder="Filter symbol / sector..."
                  className="input-terminal w-44 py-1 pl-7 pr-2 text-xs"
                />
              </div>
              <select
                aria-label="Sector filter"
                value={sectorFilter}
                onChange={(e) => setSectorFilter(e.target.value)}
                className="input-terminal py-1 pl-2 pr-6 text-xs"
              >
                {sectors.map((sec) => (
                  <option key={sec} value={sec}>
                    {sec === "ALL" ? "All Sectors" : sec}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        {!data && !loading && (
          <div className="rounded-lg border border-dashed border-subtle p-8 text-center text-xs text-ink-muted">
            Click <span className="font-semibold text-ink-primary">Run Screener</span> to scan Nifty 500 and list all S&amp;P1 BUY signal stocks (score ≥ {minScore}).
          </div>
        )}

        {loading && (
          <div className="flex items-center justify-center gap-2 rounded-lg border border-dashed border-subtle p-8 text-xs text-ink-muted">
            <Loader2 className="h-4 w-4 animate-spin text-brand" />
            Scanning Nifty 500 stocks using S&amp;P1 rules...
          </div>
        )}

        {data && !loading && !data.cache_available && (
          <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-4 text-xs text-warn">
            {data.note}
          </div>
        )}

        {data && !loading && data.cache_available && filteredItems.length === 0 && (
          <div className="rounded-lg border border-dashed border-subtle p-6 text-center text-xs text-ink-muted">
            No stocks matched score ≥ {data.min_score} for the current filter. Try lowering Min Score or changing Horizon.
          </div>
        )}

        {data && !loading && filteredItems.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-subtle text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="py-2 pr-3">Stock</th>
                  <th className="py-2 px-2">Signal</th>
                  <th className="py-2 px-2 text-right">Score</th>
                  <th className="py-2 px-2 text-right">Close</th>
                  <th className="py-2 px-2 text-right">Entry Zone</th>
                  <th className="py-2 px-2 text-right">Stop-Loss</th>
                  <th className="py-2 px-2 text-right">Target 1</th>
                  <th className="py-2 px-2 text-right">Target 2</th>
                  <th className="py-2 px-2 text-right">R:R</th>
                  <th className="py-2 px-2 text-right">RSI(14)</th>
                  <th className="py-2 pl-2 text-right">RS 50d</th>
                </tr>
              </thead>
              <tbody>
                {filteredItems.map((item) => {
                  const isSelected = selectedSymbol === item.symbol;
                  return (
                    <tr
                      key={item.symbol}
                      onClick={() => selectStock(item.symbol, item.exchange)}
                      className={cn(
                        "cursor-pointer border-b border-subtle/60 transition",
                        isSelected
                          ? "bg-brand/15"
                          : "hover:bg-elevated/80"
                      )}
                    >
                      <td className="py-2 pr-3">
                        <div className="font-mono font-bold text-ink-primary">
                          {item.symbol}
                        </div>
                        <div className="max-w-[200px] truncate text-[10px] text-ink-muted">
                          {item.company_name}
                          {item.industry ? ` · ${item.industry}` : ""}
                        </div>
                      </td>
                      <td className="py-2 px-2">
                        <span
                          className={cn(
                            "inline-flex rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase",
                            horizonBadgeClass(item.primary_horizon)
                          )}
                        >
                          {item.primary_horizon}
                        </span>
                      </td>
                      <td className="py-2 px-2 text-right font-mono">
                        <div className="font-bold text-bull">
                          {item.best_score.toFixed(1)}
                        </div>
                        <div className="text-[10px] text-ink-muted">
                          T {item.tech_score.toFixed(0)} · M {item.mood_score.toFixed(0)}
                        </div>
                      </td>
                      <td className="py-2 px-2 text-right font-mono font-semibold text-ink-primary">
                        {formatINR(item.last_price)}
                      </td>
                      <td className="py-2 px-2 text-right font-mono text-ink-secondary">
                        {item.entry_low.toFixed(1)}–{item.entry_high.toFixed(1)}
                      </td>
                      <td className="py-2 px-2 text-right font-mono text-bear">
                        {formatINR(item.stop_loss)}
                      </td>
                      <td className="py-2 px-2 text-right font-mono text-bull">
                        {formatINR(item.target_1)}
                      </td>
                      <td className="py-2 px-2 text-right font-mono text-bull">
                        {formatINR(item.target_2)}
                      </td>
                      <td className="py-2 px-2 text-right font-mono text-ink-primary">
                        1:{item.risk_reward.toFixed(2)}
                      </td>
                      <td className="py-2 px-2 text-right font-mono text-ink-secondary">
                        {item.rsi14 !== null && item.rsi14 !== undefined ? item.rsi14.toFixed(1) : "—"}
                      </td>
                      <td
                        className={cn(
                          "py-2 pl-2 text-right font-mono font-medium",
                          (item.rs_vs_nifty_50d_pct ?? 0) >= 0 ? "text-bull" : "text-bear"
                        )}
                      >
                        {item.rs_vs_nifty_50d_pct !== null && item.rs_vs_nifty_50d_pct !== undefined
                          ? `${item.rs_vs_nifty_50d_pct >= 0 ? "+" : ""}${item.rs_vs_nifty_50d_pct.toFixed(1)}%`
                          : "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {data?.note && (
          <p className="pt-1 text-[10px] text-ink-muted">{data.note}</p>
        )}
      </div>

      {/* Complete Stock Info Panel (shown when any stock is clicked) */}
      <div ref={detailRef} className="scroll-mt-16 space-y-2">
        {selectedSymbol ? (
          <>
            <div className="panel flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-sm font-bold text-ink-primary">
                  {selectedSymbol}
                </span>
                {selectedHit && (
                  <span
                    className={cn(
                      "inline-flex rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase",
                      horizonBadgeClass(selectedHit.primary_horizon)
                    )}
                  >
                    {selectedHit.primary_horizon} · Score {selectedHit.best_score.toFixed(1)}
                  </span>
                )}
                <span className="text-ink-muted">
                  Complete Live Stock Info &amp; S&amp;P1 Analysis
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <Link
                  href={`/chart?symbol=${encodeURIComponent(selectedSymbol)}&exchange=${selectedExchange}&strategy=sp1`}
                  className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2.5 py-1 font-medium text-ink-secondary hover:border-brand/50 hover:text-brand"
                >
                  <LineChart className="h-3.5 w-3.5" />
                  Open Chart
                </Link>
                <Link
                  href={`/sp2?symbol=${encodeURIComponent(selectedSymbol)}&exchange=${selectedExchange}`}
                  className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2.5 py-1 font-medium text-ink-secondary hover:border-brand/50 hover:text-brand"
                >
                  Check S&amp;P2
                </Link>
                <Link
                  href={`/desk?symbol=${encodeURIComponent(selectedSymbol)}&exchange=${selectedExchange}&side=BUY`}
                  className="rounded bg-emerald-500 px-3 py-1 font-bold text-slate-950 hover:bg-emerald-400"
                >
                  BUY on Desk
                </Link>
              </div>
            </div>

            <StockAIReport symbol={selectedSymbol} exchange={selectedExchange} />
          </>
        ) : (
          data &&
          filteredItems.length > 0 && (
            <div className="panel p-4 text-center text-xs text-ink-muted">
              Click any stock row above to view its <span className="font-semibold text-ink-primary">complete live info</span> (Fundamentals, Technicals, News &amp; Internet Mood, Stock Mood, Entry/Stop/Targets, Reasons &amp; Risks).
            </div>
          )
        )}
      </div>
    </div>
  );
}
