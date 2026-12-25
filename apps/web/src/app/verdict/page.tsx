"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  Activity,
  Award,
  CandlestickChart,
  LineChart,
  Loader2,
  Search,
  ShieldCheck,
  Sparkles,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { ErrorBanner } from "@/components/ErrorBanner";
import { FreshnessBadge } from "@/components/FreshnessBadge";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatINR, toNum } from "@/lib/format";
import type {
  CandleSeriesResponse,
  QuoteSnapshot,
  SignalResponse,
} from "@/types/api";

type CandleBar = CandleSeriesResponse["bars"][number];

function fmtSignedPct(v: number): string {
  return `${v >= 0 ? "+" : ""}${v.toFixed(2)}%`;
}

const QUICK_SYMBOLS = [
  "RELIANCE",
  "TCS",
  "HDFCBANK",
  "INFY",
  "ICICIBANK",
  "SBIN",
  "LT",
  "BHARTIARTL",
  "MARUTI",
  "SUNPHARMA",
];

const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

interface MonthSeasonality {
  monthIndex: number;
  label: string;
  avgReturnPct: number;
  winRatePct: number;
  samples: number;
}

function computeSeasonality(candles: CandleBar[]): MonthSeasonality[] {
  // Group daily candles into YYYY-MM buckets, compute monthly return = (lastClose - firstClose) / firstClose
  const monthBuckets = new Map<string, { year: number; month: number; first: number; last: number }>();
  for (const c of candles) {
    const dt = new Date(c.ts);
    if (Number.isNaN(dt.getTime())) continue;
    const y = dt.getUTCFullYear();
    const m = dt.getUTCMonth();
    const key = `${y}-${m}`;
    const existing = monthBuckets.get(key);
    const closeVal = toNum(c.close);
    if (!existing) {
      monthBuckets.set(key, { year: y, month: m, first: closeVal, last: closeVal });
    } else {
      existing.last = closeVal;
    }
  }

  const byMonth: number[][] = Array.from({ length: 12 }, () => []);
  for (const b of monthBuckets.values()) {
    if (b.first > 0) {
      byMonth[b.month].push(((b.last - b.first) / b.first) * 100);
    }
  }

  return MONTHS.map((label, idx) => {
    const rets = byMonth[idx];
    const samples = rets.length;
    if (samples === 0) {
      return { monthIndex: idx, label, avgReturnPct: 0, winRatePct: 0, samples: 0 };
    }
    const avgReturnPct = rets.reduce((a, b) => a + b, 0) / samples;
    const wins = rets.filter((r) => r > 0).length;
    return {
      monthIndex: idx,
      label,
      avgReturnPct,
      winRatePct: (wins / samples) * 100,
      samples,
    };
  });
}

function VerdictPageInner() {
  const searchParams = useSearchParams();
  const initialSym = (searchParams.get("symbol") || "RELIANCE").toUpperCase();

  const [symbol, setSymbol] = useState(initialSym);
  const [queryInput, setQueryInput] = useState(initialSym);
  const [quote, setQuote] = useState<QuoteSnapshot | null>(null);
  const [swingSignal, setSwingSignal] = useState<SignalResponse | null>(null);
  const [posSignal, setPosSignal] = useState<SignalResponse | null>(null);
  const [candles, setCandles] = useState<CandleBar[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadSymbol = useCallback(async (sym: string) => {
    const clean = sym.trim().toUpperCase();
    if (!clean) return;
    setLoading(true);
    setError(null);
    try {
      const [q, sw, pos, cdl] = await Promise.all([
        quantApi.getQuote(clean, "NSE"),
        quantApi.getSignal(clean, "swing", { exchange: "NSE" }),
        quantApi.getSignal(clean, "positional", { exchange: "NSE" }),
        quantApi.getCandles(clean, "1d", 1250, "NSE"),
      ]);
      setQuote(q);
      setSwingSignal(sw);
      setPosSignal(pos);
      setCandles(cdl.bars ?? []);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : `Could not load verdict data for ${clean}.`
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSymbol(symbol);
  }, [symbol, loadSymbol]);

  const seasonality = useMemo(() => computeSeasonality(candles), [candles]);

  const verdict = useMemo(() => {
    const swConf = swingSignal?.confidence ?? 0;
    const posConf = posSignal?.confidence ?? 0;
    const avg = Math.round((swConf + posConf) / 2);
    const hasBuy =
      swingSignal?.status === "BUY" || posSignal?.status === "BUY";
    const bothAvoid =
      swingSignal?.status === "AVOID" && posSignal?.status === "AVOID";

    if (hasBuy && avg >= 70) {
      return {
        label: "STRONG BUY",
        tone: "text-bull border-emerald-500/40 bg-emerald-500/10",
        summary: "Both trend structure and momentum align for Swing / Positional entry.",
        score: avg,
      };
    }
    if (hasBuy || avg >= 60) {
      return {
        label: "ACCUMULATE",
        tone: "text-bull border-emerald-500/30 bg-emerald-500/10",
        summary: "Constructive setup; watch volume confirmation and risk/reward levels.",
        score: avg,
      };
    }
    if (bothAvoid || avg < 35) {
      return {
        label: "AVOID",
        tone: "text-bear border-rose-500/35 bg-rose-500/10",
        summary: "Trend structure is weak or broken; wait for base formation.",
        score: avg,
      };
    }
    return {
      label: "WAIT / NEUTRAL",
      tone: "text-amber-400 border-amber-500/35 bg-amber-500/10",
      summary: "Mixed signals across timeframes; wait for a cleaner trigger.",
      score: avg,
    };
  }, [swingSignal, posSignal]);

  function handleSearchSubmit(e: React.FormEvent) {
    e.preventDefault();
    const cleaned = queryInput.trim().toUpperCase().replace(/[^A-Z0-9&.-]/g, "");
    if (cleaned) setSymbol(cleaned);
  }

  return (
    <div className="mx-auto max-w-[1280px] space-y-5">
      {/* Header + Search */}
      <div className="ph-card flex flex-wrap items-center justify-between gap-4 p-5">
        <div>
          <div className="ph-kicker">SWING &amp; POSITIONAL STOCK VERDICT</div>
          <h1 className="mt-1 flex items-center gap-2 text-2xl font-extrabold tracking-tight text-ink-primary">
            <Award className="h-6 w-6 text-brand" />
            Stock Verdict &amp; Seasonality
          </h1>
          <p className="mt-1 text-xs text-ink-muted">
            Deterministic multi-timeframe verdict, S&amp;P1/S&amp;P2 score, and 5-year monthly seasonality for any NSE stock.
          </p>
        </div>

        <form onSubmit={handleSearchSubmit} className="flex items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted" />
            <input
              type="text"
              value={queryInput}
              onChange={(e) => setQueryInput(e.target.value)}
              placeholder="Enter NSE symbol (e.g. TCS)"
              className="input-terminal h-9 w-52 pl-8 pr-3 text-xs font-mono uppercase"
            />
          </div>
          <button
            type="submit"
            className="h-9 rounded-lg bg-brand px-4 text-xs font-bold text-white transition hover:bg-blue-600"
          >
            Analyze
          </button>
        </form>
      </div>

      {/* Quick chips */}
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-[11px] font-semibold text-ink-muted">Quick picks:</span>
        {QUICK_SYMBOLS.map((sym) => (
          <button
            key={sym}
            type="button"
            onClick={() => {
              setQueryInput(sym);
              setSymbol(sym);
            }}
            className={cn(
              "rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-semibold transition",
              symbol === sym
                ? "border-brand bg-brand/15 text-brand"
                : "border-subtle bg-elevated text-ink-secondary hover:text-ink-primary"
            )}
          >
            {sym}
          </button>
        ))}
      </div>

      {error && <ErrorBanner error={error} onRetry={() => void loadSymbol(symbol)} />}

      {loading ? (
        <div className="ph-card flex min-h-[260px] flex-col items-center justify-center gap-2 text-xs text-ink-muted">
          <Loader2 className="h-6 w-6 animate-spin text-brand" />
          <span>Evaluating {symbol} Swing, Positional &amp; 5-Year Seasonality…</span>
        </div>
      ) : (
        <>
          {/* Top Verdict Summary */}
          <div className="grid gap-4 lg:grid-cols-[1.2fr_0.8fr]">
            <div className="ph-card space-y-4 p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2.5">
                    <span className="font-mono text-2xl font-extrabold text-ink-primary">
                      {symbol}
                    </span>
                    {quote && (
                      <FreshnessBadge
                        tier={quote.freshness_tier}
                        source={quote.source}
                      />
                    )}
                  </div>
                  <p className="mt-0.5 text-xs text-ink-muted">
                    {quote?.company_name || symbol} · {quote?.sector || "NSE Equity"}
                  </p>
                </div>

                {quote && (
                  <div className="text-right">
                    <div className="font-mono text-2xl font-extrabold text-ink-primary">
                      {formatINR(toNum(quote.last_price))}
                    </div>
                    <div
                      className={cn(
                        "font-mono text-xs font-bold",
                        toNum(quote.change_pct) >= 0 ? "text-bull" : "text-bear"
                      )}
                    >
                      {fmtSignedPct(toNum(quote.change_pct))}
                    </div>
                  </div>
                )}
              </div>

              <div className={cn("rounded-xl border p-4", verdict.tone)}>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold uppercase tracking-wider">
                    Overall Verdict: {verdict.label}
                  </span>
                  <span className="font-mono text-sm font-extrabold">
                    Score {verdict.score}/100
                  </span>
                </div>
                <p className="mt-1.5 text-xs opacity-90">{verdict.summary}</p>
              </div>

              <div className="flex flex-wrap gap-2 pt-1">
                <Link
                  href={`/chart?symbol=${encodeURIComponent(symbol)}`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-subtle bg-elevated px-3 py-1.5 text-xs font-semibold text-ink-primary hover:border-brand/50"
                >
                  <LineChart className="h-3.5 w-3.5 text-brand" />
                  Open Chart
                </Link>
                <Link
                  href={`/desk?symbol=${encodeURIComponent(symbol)}`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-subtle bg-elevated px-3 py-1.5 text-xs font-semibold text-ink-primary hover:border-brand/50"
                >
                  <CandlestickChart className="h-3.5 w-3.5 text-bull" />
                  Trade in Trade Lab
                </Link>
              </div>
            </div>

            {/* Swing vs Positional Breakdown */}
            <div className="ph-card grid gap-3 p-5 sm:grid-cols-2 lg:grid-cols-1">
              <div className="rounded-xl border border-subtle bg-elevated/50 p-3.5">
                <div className="flex items-center justify-between">
                  <span className="inline-flex items-center gap-1.5 text-xs font-bold text-ink-primary">
                    <Sparkles className="h-3.5 w-3.5 text-brand" />
                    Swing (2–15 sessions)
                  </span>
                  <span className="font-mono text-xs font-extrabold text-brand">
                    {swingSignal?.status ?? "—"} · {swingSignal?.confidence ?? 0}/100
                  </span>
                </div>
                <p className="mt-1.5 text-[11px] text-ink-muted">
                  {swingSignal?.summary || "No swing summary available."}
                </p>
              </div>

              <div className="rounded-xl border border-subtle bg-elevated/50 p-3.5">
                <div className="flex items-center justify-between">
                  <span className="inline-flex items-center gap-1.5 text-xs font-bold text-ink-primary">
                    <ShieldCheck className="h-3.5 w-3.5 text-bull" />
                    Positional (weeks–months)
                  </span>
                  <span className="font-mono text-xs font-extrabold text-bull">
                    {posSignal?.status ?? "—"} · {posSignal?.confidence ?? 0}/100
                  </span>
                </div>
                <p className="mt-1.5 text-[11px] text-ink-muted">
                  {posSignal?.summary || "No positional summary available."}
                </p>
              </div>
            </div>
          </div>

          {/* 12-Month Seasonality Heatmap */}
          <div className="ph-card p-5">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="flex items-center gap-2 text-base font-extrabold text-ink-primary">
                  <Activity className="h-4 w-4 text-brand" />
                  Monthly Seasonality (Up to 5 Years Historical)
                </h2>
                <p className="text-[11px] text-ink-muted">
                  Average monthly return % and historical win rate computed from daily adjusted NSE candles.
                </p>
              </div>
              <span className="font-mono text-[10px] text-ink-muted">
                {candles.length} daily bars analyzed
              </span>
            </div>

            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4 md:grid-cols-6 lg:grid-cols-12">
              {seasonality.map((m) => {
                const pos = m.avgReturnPct >= 0;
                return (
                  <div
                    key={m.label}
                    className={cn(
                      "rounded-xl border p-3 text-center transition",
                      m.samples === 0
                        ? "border-subtle bg-elevated/30 text-ink-muted"
                        : pos
                          ? "border-emerald-500/30 bg-emerald-500/10"
                          : "border-rose-500/30 bg-rose-500/10"
                    )}
                  >
                    <div className="text-[11px] font-bold text-ink-secondary">
                      {m.label}
                    </div>
                    <div
                      className={cn(
                        "mt-1 flex items-center justify-center gap-0.5 font-mono text-sm font-extrabold",
                        m.samples === 0
                          ? "text-ink-muted"
                          : pos
                            ? "text-bull"
                            : "text-bear"
                      )}
                    >
                      {m.samples > 0 &&
                        (pos ? (
                          <TrendingUp className="h-3 w-3" />
                        ) : (
                          <TrendingDown className="h-3 w-3" />
                        ))}
                      {m.samples > 0 ? fmtSignedPct(m.avgReturnPct) : "—"}
                    </div>
                    <div className="mt-1 font-mono text-[10px] text-ink-muted">
                      {m.samples > 0
                        ? `${Math.round(m.winRatePct)}% win (${m.samples}y)`
                        : "No data"}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </>
      )}
    </div>
  );
}

export default function VerdictPage() {
  return (
    <React.Suspense
      fallback={
        <div className="p-6 text-xs text-ink-muted">Loading Stock Verdict…</div>
      }
    >
      <VerdictPageInner />
    </React.Suspense>
  );
}
