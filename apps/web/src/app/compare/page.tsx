"use client";

import React, { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowLeft, ArrowUpRight, GitCompare, Loader2, Search } from "lucide-react";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatINR } from "@/lib/format";
import type { CompareResponse, CompareStock } from "@/types/api";

const COLORS = ["#1E6FD9", "#047857", "#C2410C", "#6D3BD6"];

const SCREEN_LABELS: Record<string, string> = {
  stage2: "Stage 2",
  swing_pullback: "20-EMA Pullback",
  breakout_55d: "55D Breakout",
  vcp_base: "VCP Base",
  high_52w: "52W High",
  volume_shockers: "Volume Shock",
  rs_leaders: "RS Leader",
  rsi_screen: "RSI Extreme",
  supertrend: "Supertrend Flip",
  macd_cross: "MACD Cross",
  ma_cross: "MA Cross",
  breakdown: "Breakdown",
  convergence: "Convergence",
};

function signed(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined) return "—";
  return `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(digits)}%`;
}

function tone(v: number | null | undefined): string {
  if (v === null || v === undefined) return "text-ink-muted";
  return v >= 0 ? "text-bull" : "text-bear";
}

function normalizedSeries(values: number[]): number[] {
  if (values.length === 0) return [];
  const base = values[0] || 1;
  return values.map((v) => (v / base) * 100);
}

function ComparisonChart({
  stocks,
  benchmark,
}: {
  stocks: CompareStock[];
  benchmark: number[];
}) {
  const W = 680;
  const H = 220;
  const PAD = 8;

  const series = useMemo(() => {
    const out: Array<{ label: string; color: string; values: number[]; dashed?: boolean }> = [];
    stocks.forEach((s, i) => {
      if (s.sparkline && s.sparkline.length > 1) {
        out.push({
          label: s.symbol,
          color: COLORS[i % COLORS.length],
          values: normalizedSeries(s.sparkline),
        });
      }
    });
    if (benchmark.length > 1) {
      out.push({
        label: "NIFTY 50",
        color: "#94a3b8",
        values: normalizedSeries(benchmark),
        dashed: true,
      });
    }
    return out;
  }, [stocks, benchmark]);

  const allVals = series.flatMap((s) => s.values);
  if (allVals.length === 0) {
    return (
      <div className="flex h-48 items-center justify-center text-xs text-ink-muted">
        No price history available for the selected symbols.
      </div>
    );
  }
  const minV = Math.min(...allVals, 98);
  const maxV = Math.max(...allVals, 102);
  const span = maxV - minV || 1;
  const yFor = (v: number) => H - PAD - ((v - minV) / span) * (H - PAD * 2);

  return (
    <div>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="h-52 w-full"
        role="img"
        aria-label="Normalised performance comparison chart"
        preserveAspectRatio="none"
      >
        <line
          x1={0}
          x2={W}
          y1={yFor(100)}
          y2={yFor(100)}
          stroke="var(--border-subtle)"
          strokeDasharray="4 4"
        />
        {series.map((s) => {
          const pts = s.values
            .map((v, i) => {
              const x = s.values.length > 1 ? (i / (s.values.length - 1)) * W : 0;
              return `${x.toFixed(1)},${yFor(v).toFixed(1)}`;
            })
            .join(" ");
          return (
            <polyline
              key={s.label}
              points={pts}
              fill="none"
              stroke={s.color}
              strokeWidth={s.dashed ? 1.5 : 2}
              strokeDasharray={s.dashed ? "5 4" : undefined}
              vectorEffect="non-scaling-stroke"
            />
          );
        })}
      </svg>
      <div className="mt-2 flex flex-wrap gap-3 text-[11px] font-semibold">
        {series.map((s) => (
          <span key={s.label} className="inline-flex items-center gap-1.5 text-ink-secondary">
            <span
              className="inline-block h-0.5 w-4 rounded"
              style={{ backgroundColor: s.color }}
            />
            {s.label}
          </span>
        ))}
      </div>
      <p className="mt-1 text-[10px] text-ink-muted">
        Normalised to 100 at the start of the last ~120 sessions. NIFTY 50 shown as a dashed
        benchmark.
      </p>
    </div>
  );
}

function CompareInner() {
  const searchParams = useSearchParams();
  const initial = (searchParams.get("symbols") || "RELIANCE,TCS,HDFCBANK")
    .split(",")
    .map((s) => s.trim().toUpperCase())
    .filter(Boolean)
    .slice(0, 4);

  const [inputText, setInputText] = useState(initial.join(", "));
  const [symbols, setSymbols] = useState<string[]>(initial);
  const [data, setData] = useState<CompareResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (syms: string[]) => {
    if (syms.length === 0) {
      setData(null);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await quantApi.compareStocks(syms);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to compare stocks right now.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(symbols);
  }, [load, symbols]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const parsed = Array.from(
      new Set(
        inputText
          .toUpperCase()
          .split(/[\s,]+/)
          .map((s) => s.trim())
          .filter(Boolean)
      )
    ).slice(0, 4);
    setSymbols(parsed);
  };

  const validStocks = (data?.stocks ?? []).filter((s) => s.last_price !== null && s.last_price !== undefined);

  const rows: Array<{
    label: string;
    render: (s: CompareStock) => React.ReactNode;
  }> = [
    {
      label: "Company",
      render: (s) => (
        <span className="block max-w-[180px] truncate text-[11px] text-ink-muted">
          {s.company_name || "—"}
        </span>
      ),
    },
    {
      label: "Industry",
      render: (s) => <span className="text-[11px] text-ink-secondary">{s.industry || "—"}</span>,
    },
    {
      label: "Cap tier",
      render: (s) => (
        <span className="rounded-full border border-subtle bg-elevated px-2 py-0.5 text-[10px] font-semibold">
          {s.cap_tier || "—"}
        </span>
      ),
    },
    {
      label: "Close",
      render: (s) =>
        s.last_price !== null && s.last_price !== undefined ? formatINR(s.last_price) : "—",
    },
    {
      label: "Day change",
      render: (s) => (
        <span className={cn("font-mono font-semibold", tone(s.day_change_pct))}>
          {signed(s.day_change_pct, 2)}
        </span>
      ),
    },
    { label: "1 month", render: (s) => <span className={tone(s.return_1m_pct)}>{signed(s.return_1m_pct)}</span> },
    { label: "3 months", render: (s) => <span className={tone(s.return_3m_pct)}>{signed(s.return_3m_pct)}</span> },
    { label: "6 months", render: (s) => <span className={tone(s.return_6m_pct)}>{signed(s.return_6m_pct)}</span> },
    { label: "12 months", render: (s) => <span className={tone(s.return_12m_pct)}>{signed(s.return_12m_pct)}</span> },
    {
      label: "RSI (14)",
      render: (s) => (s.rsi14 !== null && s.rsi14 !== undefined ? s.rsi14.toFixed(1) : "—"),
    },
    {
      label: "RS rating",
      render: (s) =>
        s.rs_rating !== null && s.rs_rating !== undefined ? (
          <span
            className={cn(
              "rounded-full px-2 py-0.5 font-mono text-[10px] font-bold",
              s.rs_rating >= 80 ? "bg-emerald-500/15 text-bull" : "bg-elevated text-ink-secondary"
            )}
          >
            {Math.round(s.rs_rating)}
          </span>
        ) : (
          "—"
        ),
    },
    {
      label: "Stage",
      render: (s) =>
        s.stage ? (
          <span
            className={cn(
              "rounded-full px-2 py-0.5 text-[10px] font-bold",
              s.stage === 2
                ? "bg-emerald-500/15 text-bull"
                : s.stage === 4
                  ? "bg-rose-500/15 text-bear"
                  : "bg-elevated text-ink-secondary"
            )}
            title={s.stage_label}
          >
            Stage {s.stage}
          </span>
        ) : (
          "—"
        ),
    },
    {
      label: "From 52W high",
      render: (s) =>
        s.dist_from_52w_high_pct !== null && s.dist_from_52w_high_pct !== undefined
          ? `${s.dist_from_52w_high_pct.toFixed(1)}%`
          : "—",
    },
    {
      label: "Vol vs 50D avg",
      render: (s) =>
        s.rel_volume_50d !== null && s.rel_volume_50d !== undefined
          ? `${s.rel_volume_50d.toFixed(2)}×`
          : "—",
    },
    {
      label: "ATR %",
      render: (s) =>
        s.atr_pct !== null && s.atr_pct !== undefined ? `${s.atr_pct.toFixed(1)}%` : "—",
    },
    {
      label: "Matched screens",
      render: (s) => (
        <div className="flex max-w-[180px] flex-wrap gap-1">
          {s.matched_screens.length === 0 ? (
            <span className="text-ink-muted">—</span>
          ) : (
            s.matched_screens.slice(0, 4).map((sid) => (
              <span
                key={sid}
                className="rounded-full border border-subtle bg-elevated px-1.5 py-0.5 text-[9px] font-semibold text-ink-secondary"
              >
                {SCREEN_LABELS[sid] ?? sid}
              </span>
            ))
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="mx-auto max-w-[1200px] space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link href="/screens" className="inline-flex items-center gap-1.5 text-xs font-bold text-brand hover:underline">
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to screens
        </Link>
        <Link href="/sp1" className="inline-flex items-center gap-1 text-xs font-bold text-brand hover:underline">
          Open S&amp;P1 screener <ArrowUpRight className="h-3.5 w-3.5" />
        </Link>
      </div>

      <section className="ph-card">
        <div className="ph-kicker">Tool · Relative comparison</div>
        <div className="mt-1 flex items-center gap-2">
          <GitCompare className="h-5 w-5 text-brand" />
          <h1 className="text-2xl font-extrabold tracking-tight">Compare stocks</h1>
        </div>
        <p className="mt-1 max-w-2xl text-xs leading-relaxed text-ink-muted">
          Put up to four NSE stocks side by side: price, returns, RS rating, stage, RSI, distance
          from the 52-week high, volume trend and matched swing/positional screens.
        </p>
        <form onSubmit={handleSubmit} className="mt-4 flex flex-wrap items-end gap-2">
          <div className="min-w-[240px] flex-1">
            <label
              htmlFor="compare-symbols"
              className="mb-1 block text-[10px] font-semibold uppercase tracking-wider text-ink-muted"
            >
              Symbols (comma separated, max 4)
            </label>
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted" />
              <input
                id="compare-symbols"
                type="text"
                value={inputText}
                onChange={(e) => setInputText(e.target.value.toUpperCase())}
                placeholder="RELIANCE, TCS, HDFCBANK"
                className="input-terminal w-full py-2 pl-8 pr-2.5 font-mono text-xs uppercase"
              />
            </div>
          </div>
          <button
            type="submit"
            className="rounded-lg bg-brand px-4 py-2 text-xs font-bold text-white transition hover:bg-[#175BB5]"
          >
            Compare
          </button>
        </form>
        <div className="mt-2 flex flex-wrap gap-1.5">
          {["RELIANCE, TCS, HDFCBANK", "CUPID, ATHERENERG, TCS"].map((preset) => (
            <button
              key={preset}
              type="button"
              onClick={() => {
                setInputText(preset);
                setSymbols(preset.split(",").map((s) => s.trim()));
              }}
              className="rounded-full border border-subtle bg-elevated px-2.5 py-1 text-[10px] font-semibold text-ink-secondary hover:border-brand/50 hover:text-brand"
            >
              {preset}
            </button>
          ))}
        </div>
      </section>

      {loading && (
        <div className="ph-card flex items-center justify-center gap-2 py-12 text-xs text-ink-muted">
          <Loader2 className="h-4 w-4 animate-spin text-brand" />
          Loading comparison…
        </div>
      )}

      {!loading && error && (
        <div className="ph-card flex flex-wrap items-center justify-between gap-2 text-xs text-ink-muted">
          <span>{error}</span>
          <button
            type="button"
            onClick={() => void load(symbols)}
            className="rounded-lg bg-brand px-3 py-1.5 text-xs font-bold text-white"
          >
            Retry
          </button>
        </div>
      )}

      {!loading && !error && data && validStocks.length > 0 && (
        <>
          <section className="ph-card">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="ph-kicker">Normalised performance</div>
                <h2 className="mt-1 text-sm font-extrabold tracking-tight">
                  Price performance compared with Nifty 50
                </h2>
              </div>
              {data.as_of_session && (
                <span className="rounded-full border border-subtle bg-elevated px-2.5 py-1 font-mono text-[10px] text-ink-muted">
                  As of {data.as_of_session}
                </span>
              )}
            </div>
            <ComparisonChart stocks={validStocks} benchmark={data.benchmark_sparkline ?? []} />
          </section>

          <section className="ph-card p-0">
            <div className="border-b border-subtle px-5 py-4">
              <div className="ph-kicker">Side-by-side scorecard</div>
              <h2 className="mt-1 text-sm font-extrabold tracking-tight">
                {validStocks.map((s) => s.symbol).join(" vs ")}
              </h2>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px] border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-subtle text-[10px] font-bold uppercase tracking-wider text-ink-muted">
                    <th className="px-5 py-3">Metric</th>
                    {data.stocks.map((s, idx) => (
                      <th key={s.symbol} className="px-3 py-3">
                        <Link
                          href={`/chart?symbol=${encodeURIComponent(s.symbol)}&exchange=NSE`}
                          className="inline-flex items-center gap-1.5 font-mono text-xs font-extrabold hover:underline"
                          style={{ color: COLORS[idx % COLORS.length] }}
                        >
                          {s.symbol}
                          <ArrowUpRight className="h-3 w-3" />
                        </Link>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <tr key={row.label} className="border-b border-subtle/60 last:border-b-0">
                      <td className="px-5 py-2.5 text-[11px] font-semibold text-ink-muted">
                        {row.label}
                      </td>
                      {data.stocks.map((s) => (
                        <td key={s.symbol} className="px-3 py-2.5 font-mono text-xs text-ink-primary">
                          {row.render(s)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {data.note && (
              <div className="border-t border-subtle px-5 py-3 text-[10px] text-ink-muted">
                {data.note} · Educational research only — not investment advice.
              </div>
            )}
          </section>
        </>
      )}

      {!loading && !error && data && validStocks.length === 0 && (
        <div className="ph-card py-10 text-center text-xs text-ink-muted">
          No data found for {symbols.join(", ")}. Check the symbols and try again.
        </div>
      )}
    </div>
  );
}

export default function ComparePage() {
  return (
    <Suspense
      fallback={
        <div className="ph-card p-8 text-center text-xs text-ink-muted">
          Loading compare stocks...
        </div>
      }
    >
      <CompareInner />
    </Suspense>
  );
}
