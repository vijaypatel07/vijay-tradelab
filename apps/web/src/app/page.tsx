"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Activity,
  ArrowRight,
  ArrowUpRight,
  BarChart3,
  CandlestickChart,
  CheckCircle2,
  Clock,
  FlaskConical,
  Gauge,
  Globe2,
  LineChart,
  Loader2,
  Radar,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Star,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { FiiDiiPanel } from "@/components/FiiDiiPanel";
import { FollowTheMoney } from "@/components/FollowTheMoney";
import { GlidingTabs } from "@/components/GlidingTabs";
import { GlobalMacroPanel } from "@/components/GlobalMacroPanel";
import { LiveEventsCard } from "@/components/LiveEventsCard";
import { LiveMarketNews } from "@/components/LiveMarketNews";
import { MarketMoodGauge, type MoodSubFactor } from "@/components/MarketMoodGauge";
import { MarketStoriesCarousel } from "@/components/MarketStoriesCarousel";
import { MiniSparkline } from "@/components/MiniSparkline";
import { MoneyFlowAndMovers } from "@/components/MoneyFlowAndMovers";
import {
  PositionSizeCalculator,
  type PositionCalcPrefill,
} from "@/components/PositionSizeCalculator";
import { SectorHeatmap } from "@/components/SectorHeatmap";
import {
  StockQuickDrawer,
  type QuickDrawerStock,
} from "@/components/StockQuickDrawer";
import { TickerMarquee } from "@/components/TickerMarquee";
import { useWorkspace } from "@/context/WorkspaceContext";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatCompactINR, formatINR, toNum } from "@/lib/format";
import type {
  MarketIndexSnapshot,
  MarketOverviewResponse,
  Sp1ScreenerHit,
  Sp1ScreenerResponse,
} from "@/types/api";

const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));

function formatSessionDate(raw?: string | null): string {
  if (!raw) return "—";
  const date = new Date(raw.length === 10 ? `${raw}T00:00:00` : raw);
  if (Number.isNaN(date.getTime())) return raw.slice(0, 10);
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(date);
}

function signedPct(value: number): string {
  return `${value >= 0 ? "+" : "−"}${Math.abs(value).toFixed(2)}%`;
}

function horizonBadgeClass(h: Sp1ScreenerHit["primary_horizon"]): string {
  if (h === "BOTH") return "border-emerald-500/40 bg-emerald-500/15 text-bull";
  if (h === "POSITIONAL") return "border-sky-500/40 bg-sky-500/15 text-sky-700 dark:text-sky-300";
  return "border-amber-500/40 bg-amber-500/15 text-warn";
}

function moodLabel(score: number): string {
  if (score >= 70) return "Greed";
  if (score >= 55) return "Neutral";
  if (score >= 40) return "Caution";
  return "Fear";
}

function pickIndices(indices: MarketIndexSnapshot[]): MarketIndexSnapshot[] {
  const usable = indices.filter(
    (i) => i.available && i.last_price !== null && i.last_price !== undefined
  );
  const wanted = [/nifty\s*50/i, /bank/i, /sensex/i, /vix/i];
  const picked: MarketIndexSnapshot[] = [];
  for (const rx of wanted) {
    const match = usable.find(
      (i) => rx.test(i.name) && !picked.some((p) => p.symbol === i.symbol)
    );
    if (match) picked.push(match);
  }
  for (const idx of usable) {
    if (picked.length >= 3) break;
    if (!picked.some((p) => p.symbol === idx.symbol)) picked.push(idx);
  }
  return picked.slice(0, 4);
}

interface ScreenTile {
  href: string;
  title: string;
  description: string;
  icon: React.ComponentType<{ className?: string }>;
  tileBg: string;
  tileText: string;
  iconGradient: string;
  badge: string;
}

const SCREEN_TILES: ScreenTile[] = [
  {
    href: "/sp1",
    title: "S&P1 AI Stock Screener",
    description: "Scan Nifty 500 for swing + positional BUY signals with entry, stop-loss and targets.",
    icon: Sparkles,
    tileBg: "bg-[#E8F1FE] dark:bg-sky-950/40",
    tileText: "text-[#1D62C6] dark:text-sky-300",
    iconGradient: "from-[#4C9BFF] to-[#1D62C6]",
    badge: "Nifty 500",
  },
  {
    href: "/sp2",
    title: "S&P2 Signals",
    description: "Deterministic swing & positional checklist with regime gate, trade plan and stats.",
    icon: ShieldCheck,
    tileBg: "bg-[#E5F8F0] dark:bg-emerald-950/40",
    tileText: "text-[#047857] dark:text-emerald-300",
    iconGradient: "from-[#34D399] to-[#047857]",
    badge: "Per stock",
  },
  {
    href: "/scanner",
    title: "Custom Scanner",
    description: "Filter stocks by RSI, EMA20, relative volume and MACD on your own watchlist.",
    icon: Radar,
    tileBg: "bg-[#F2EDFE] dark:bg-violet-950/40",
    tileText: "text-[#6D3BD6] dark:text-violet-300",
    iconGradient: "from-[#A78BFA] to-[#6D3BD6]",
    badge: "Rule based",
  },
  {
    href: "/backtest",
    title: "Backtesting",
    description: "Test swing and positional rules on NSE daily bars, with brokerage, STT and slippage.",
    icon: FlaskConical,
    tileBg: "bg-[#FFF1E6] dark:bg-orange-950/40",
    tileText: "text-[#C2410C] dark:text-orange-300",
    iconGradient: "from-[#FB923C] to-[#C2410C]",
    badge: "Costs included",
  },
  {
    href: "/chart",
    title: "Live Charts",
    description: "NSE charts with S&P1 / S&P2 overlays, indicators and trade planning levels.",
    icon: LineChart,
    tileBg: "bg-[#FDECF4] dark:bg-pink-950/40",
    tileText: "text-[#BE185D] dark:text-pink-300",
    iconGradient: "from-[#F472B6] to-[#BE185D]",
    badge: "Daily & intraday",
  },
  {
    href: "/desk",
    title: "Paper Trading",
    description: "Practise swing and positional entries with virtual money, real NSE prices and costs.",
    icon: CandlestickChart,
    tileBg: "bg-[#E3F7FB] dark:bg-cyan-950/40",
    tileText: "text-[#0E7490] dark:text-cyan-300",
    iconGradient: "from-[#22D3EE] to-[#0E7490]",
    badge: "Virtual ₹",
  },
  {
    href: "/watchlist",
    title: "Watchlist",
    description: "Keep a focused list of swing and positional candidates with live quotes.",
    icon: Star,
    tileBg: "bg-[#E8F1FE] dark:bg-sky-950/40",
    tileText: "text-[#1D62C6] dark:text-sky-300",
    iconGradient: "from-[#4C9BFF] to-[#1D62C6]",
    badge: "Your picks",
  },
  {
    href: "/markets",
    title: "Market Overview",
    description: "Benchmark indices, liquid movers and market status in one place.",
    icon: Globe2,
    tileBg: "bg-[#E5F8F0] dark:bg-emerald-950/40",
    tileText: "text-[#047857] dark:text-emerald-300",
    iconGradient: "from-[#34D399] to-[#047857]",
    badge: "NSE pulse",
  },
];

export default function HomePage() {
  const { activePortfolio, marketStatus } = useWorkspace();

  const [overview, setOverview] = useState<MarketOverviewResponse | null>(null);
  const [scan, setScan] = useState<Sp1ScreenerResponse | null>(null);
  const [loadingOverview, setLoadingOverview] = useState(true);
  const [loadingScan, setLoadingScan] = useState(true);
  const [scanError, setScanError] = useState<string | null>(null);
  const [previewSort, setPreviewSort] = useState<"score" | "relvol" | "rr" | "rs">("score");
  const [drawerStock, setDrawerStock] = useState<QuickDrawerStock | null>(null);
  const [calcPrefill, setCalcPrefill] = useState<PositionCalcPrefill | null>(null);

  const openStockDrawer = useCallback(
    (symbol: string, exchange: "NSE" | "BSE" = "NSE", hit?: Sp1ScreenerHit) => {
      const mover = overview?.movers?.find((m) => m.symbol === symbol);
      const foundHit = hit ?? scan?.items?.find((i) => i.symbol === symbol);
      setDrawerStock({
        symbol,
        exchange,
        companyName: mover?.company_name ?? foundHit?.company_name,
        sector: mover?.sector ?? foundHit?.industry ?? undefined,
        lastPrice: mover ? toNum(mover.last_price) : foundHit?.last_price,
        changePct: mover ? toNum(mover.change_pct) : undefined,
        hit: foundHit,
      });
    },
    [overview?.movers, scan?.items]
  );

  const handleUseInCalculator = useCallback((stock: QuickDrawerStock) => {
    const hit = stock.hit;
    if (!hit) return;
    setCalcPrefill({
      symbol: hit.symbol,
      entry: (hit.entry_low + hit.entry_high) / 2 || hit.last_price,
      stopLoss: hit.stop_loss,
      target: hit.target_1,
    });
    const el = document.getElementById("position-calculator");
    if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
  }, []);

  const loadOverview = useCallback(async () => {
    setLoadingOverview(true);
    try {
      const res = await quantApi.getMarketOverview();
      setOverview(res);
    } catch {
      setOverview(null);
    } finally {
      setLoadingOverview(false);
    }
  }, []);

  const loadScan = useCallback(async () => {
    setLoadingScan(true);
    setScanError(null);
    try {
      const res = await quantApi.runSp1Screener({
        mode: "both",
        min_score: 70,
        limit: 150,
      });
      setScan(res);
      if (!res.cache_available && res.note) {
        setScanError(res.note);
      }
    } catch (err) {
      setScanError(
        err instanceof Error ? err.message : "Unable to run the S&P1 scan right now."
      );
    } finally {
      setLoadingScan(false);
    }
  }, []);

  useEffect(() => {
    void loadOverview();
    void loadScan();
  }, [loadOverview, loadScan]);

  const indices = useMemo(
    () => pickIndices(overview?.indices ?? []),
    [overview?.indices]
  );
  const movers = useMemo(() => overview?.movers ?? [], [overview?.movers]);

  const { gainers, losers } = useMemo(() => {
    const withChange = movers.filter((m) => Number.isFinite(toNum(m.change_pct)));
    return {
      gainers: [...withChange]
        .filter((m) => toNum(m.change_pct) > 0)
        .sort((a, b) => toNum(b.change_pct) - toNum(a.change_pct))
        .slice(0, 5),
      losers: [...withChange]
        .filter((m) => toNum(m.change_pct) < 0)
        .sort((a, b) => toNum(a.change_pct) - toNum(b.change_pct))
        .slice(0, 5),
    };
  }, [movers]);

  const mood = useMemo(() => {
    const adv = movers.filter((m) => toNum(m.change_pct) > 0).length;
    const dec = movers.filter((m) => toNum(m.change_pct) < 0).length;
    const breadthPct = adv + dec > 0 ? (adv / (adv + dec)) * 100 : 50;
    const idxChanges = indices
      .map((i) => i.change_pct)
      .filter((v): v is string | number => v !== null && v !== undefined)
      .map((v) => toNum(v));
    const avgIdxChg =
      idxChanges.length > 0
        ? idxChanges.reduce((a, b) => a + b, 0) / idxChanges.length
        : 0;
    const momentumFactor = clamp(50 + avgIdxChg * 16, 0, 100);
    const scanned = scan?.scanned_count ?? 0;
    const buyCount = scan?.buy_count ?? 0;
    const buyDensity = scanned > 0 ? clamp((buyCount / scanned) * 450, 0, 100) : 50;
    const posShare =
      buyCount > 0
        ? clamp(((scan?.positional_buy_count ?? 0) + (scan?.both_buy_count ?? 0)) / buyCount * 100, 0, 100)
        : 50;

    const score = Math.round(
      clamp(0.45 * breadthPct + 0.3 * momentumFactor + 0.15 * buyDensity + 0.1 * posShare, 0, 100)
    );
    const factors: MoodSubFactor[] = [
      { label: "Index Momentum", value: momentumFactor, hint: "Average daily move across benchmark indices" },
      { label: "Market Breadth", value: breadthPct, hint: "Share of advancing liquid NSE movers" },
      { label: "BUY Density", value: buyDensity, hint: "Proportion of scanned Nifty 500 triggering S&P1 BUY" },
      { label: "Positional Tilt", value: posShare, hint: "Share of BUY setups qualified for positional trend" },
    ];
    return { score, label: moodLabel(score), adv, dec, factors };
  }, [movers, indices, scan]);

  const sessionDate = formatSessionDate(
    scan?.as_of_session ?? overview?.generated_at ?? null
  );
  const asOfSession = scan?.as_of_session ?? null;

  const previewItems = useMemo(() => {
    const items = [...(scan?.items ?? [])];
    if (previewSort === "relvol") {
      items.sort(
        (a, b) =>
          (b.rel_volume ?? -1) - (a.rel_volume ?? -1) || b.best_score - a.best_score
      );
    } else if (previewSort === "rr") {
      items.sort(
        (a, b) => b.risk_reward - a.risk_reward || b.best_score - a.best_score
      );
    } else if (previewSort === "rs") {
      items.sort(
        (a, b) =>
          (b.rs_vs_nifty_50d_pct ?? -999) - (a.rs_vs_nifty_50d_pct ?? -999) ||
          b.best_score - a.best_score
      );
    } else {
      items.sort(
        (a, b) =>
          (a.primary_horizon === "BOTH" ? 0 : 1) - (b.primary_horizon === "BOTH" ? 0 : 1) ||
          b.best_score - a.best_score ||
          a.symbol.localeCompare(b.symbol)
      );
    }
    return items.slice(0, 8);
  }, [scan, previewSort]);

  const topSectors = useMemo(() => {
    const counts = new Map<string, number>();
    for (const item of scan?.items ?? []) {
      if (item.industry) counts.set(item.industry, (counts.get(item.industry) ?? 0) + 1);
    }
    return Array.from(counts.entries())
      .sort((a, b) => b[1] - a[1])
      .slice(0, 5);
  }, [scan]);

  const scanSummary = useMemo(() => {
    const scanned = scan?.scanned_count ?? 0;
    const swing = scan?.swing_buy_count ?? 0;
    const positional = scan?.positional_buy_count ?? 0;
    const both = scan?.both_buy_count ?? 0;
    const denom = Math.max(1, scanned);
    return {
      scanned,
      universe: scan?.universe_size ?? 0,
      buy: scan?.buy_count ?? 0,
      swing,
      positional,
      both,
      swingPct: clamp(Math.round((swing / denom) * 100), 0, 100),
      posPct: clamp(Math.round((positional / denom) * 100), 0, 100),
      bothPct: clamp(Math.round((both / denom) * 100), 0, 100),
    };
  }, [scan]);

  return (
    <div className="space-y-8">
      {(loadingOverview || loadingScan) && (
        <div className="vtl-progress-bar -mx-4 -mt-4 sm:-mx-6 sm:-mt-6 lg:-mx-8 lg:-mt-8" />
      )}
      {/* Hero */}
      <section className="ph-hero relative -mx-4 -mt-4 overflow-hidden text-white sm:-mx-6 sm:-mt-6 lg:-mx-8 lg:-mt-8">
        <div className="mx-auto grid max-w-[1280px] gap-10 px-4 py-12 sm:px-6 lg:grid-cols-[1.15fr_1fr] lg:items-center lg:gap-14 lg:py-16">
          <div>
            <span className="inline-flex items-center gap-2 rounded-full border border-white/20 bg-white/10 px-3 py-1 text-[11px] font-bold uppercase tracking-wider text-[#D5E1F5]">
              <Sparkles className="h-3.5 w-3.5 text-gold" />
              NSE · Swing &amp; Positional Only
            </span>
            <h1 className="mt-4 text-balance text-4xl font-extrabold leading-[1.1] tracking-tight sm:text-5xl">
              Find swing &amp; positional setups across{" "}
              <span className="text-gold">every NSE stock</span>.
            </h1>
            <p className="mt-4 max-w-xl text-[15.5px] leading-relaxed text-[#D5E1F5]">
              The S&amp;P1 AI Stock Analyst screener and S&amp;P2 rule-based signals scan
              the Nifty 500 for high-conviction BUY setups — swing (2–15 sessions) and
              positional (weeks to months) — complete with entry zone, stop-loss and
              targets. No intraday noise, no tips.
            </p>

            <div className="mt-6 flex flex-wrap gap-2.5">
              <Link
                href="/sp1"
                className="inline-flex items-center gap-2 rounded-xl bg-brand px-5 py-3 text-sm font-bold text-white shadow-[0_10px_24px_rgba(30,111,217,0.35)] transition hover:bg-[#175BB5]"
              >
                <Sparkles className="h-4 w-4" />
                Open Swing Screener
              </Link>
              <Link
                href="/sp2"
                className="inline-flex items-center gap-2 rounded-xl border border-white/40 px-5 py-3 text-sm font-bold text-white transition hover:border-white hover:bg-white/10"
              >
                <ShieldCheck className="h-4 w-4" />
                Positional Signals
              </Link>
              <Link
                href="/backtest"
                className="inline-flex items-center gap-2 rounded-xl px-4 py-3 text-sm font-bold text-[#D5E1F5] transition hover:text-gold"
              >
                <FlaskConical className="h-4 w-4" />
                Backtest a rule
              </Link>
            </div>

            <div className="mt-8 grid max-w-lg grid-cols-3 gap-4">
              <div>
                <div className="text-2xl font-extrabold tracking-tight">
                  {loadingScan ? "…" : scan?.universe_size?.toLocaleString("en-IN") || "500"}
                </div>
                <div className="mt-0.5 text-[11px] leading-tight text-[#D5E1F5]">
                  NSE stocks in the default scan
                </div>
              </div>
              <div>
                <div className="text-2xl font-extrabold tracking-tight text-gold">
                  {loadingScan ? "…" : scanSummary.buy}
                </div>
                <div className="mt-0.5 text-[11px] leading-tight text-[#D5E1F5]">
                  BUY signals at score ≥ 70
                </div>
              </div>
              <div>
                <div className="text-2xl font-extrabold tracking-tight">
                  2
                </div>
                <div className="mt-0.5 text-[11px] leading-tight text-[#D5E1F5]">
                  Horizons: swing &amp; positional
                </div>
              </div>
            </div>
          </div>

          {/* Snapshot card */}
          <div className="rounded-2xl border border-white/10 bg-white p-5 text-ink-primary shadow-[0_24px_60px_rgba(4,14,38,0.4)] sm:p-6">
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="ph-kicker text-brand">Market pulse</div>
                <div className="mt-0.5 text-lg font-extrabold tracking-tight">
                  {sessionDate}
                </div>
              </div>
              <span
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[10px] font-bold uppercase",
                  (marketStatus?.is_open ?? false)
                    ? "bg-emerald-500/15 text-bull"
                    : "bg-elevated text-ink-muted"
                )}
              >
                <span
                  className={cn(
                    "h-1.5 w-1.5 rounded-full",
                    marketStatus?.is_open ? "bg-emerald-500" : "bg-slate-400"
                  )}
                />
                {marketStatus?.status?.replace("_", " ") ?? "MARKET"}
              </span>
            </div>

            <div className="mt-4 space-y-1">
              {loadingOverview && indices.length === 0 && (
                <div className="flex items-center gap-2 py-6 text-xs text-ink-muted">
                  <Loader2 className="h-4 w-4 animate-spin text-brand" />
                  Loading indices…
                </div>
              )}
              {indices.map((idx) => {
                const chg = toNum(idx.change_pct);
                const up = chg >= 0;
                return (
                  <div
                    key={idx.symbol}
                    className="flex items-center justify-between gap-3 border-t border-subtle py-2.5 first:border-t-0"
                  >
                    <div className="min-w-0">
                      <div className="truncate text-xs font-bold text-ink-primary">
                        {idx.name}
                      </div>
                      <div className="text-[10px] text-ink-muted">
                        {idx.exchange} close
                      </div>
                    </div>
                    <div className="shrink-0 text-right">
                      <div className="font-mono text-sm font-bold text-ink-primary">
                        {formatINR(idx.last_price, { decimals: 2 })}
                      </div>
                      <div
                        className={cn(
                          "font-mono text-[11px] font-bold",
                          up ? "text-bull" : "text-bear"
                        )}
                      >
                        {signedPct(chg)}
                      </div>
                    </div>
                  </div>
                );
              })}
              {!loadingOverview && indices.length === 0 && (
                <div className="py-4 text-xs text-ink-muted">
                  Index quotes are temporarily unavailable.
                </div>
              )}
            </div>

            <div className="mt-4 rounded-xl border border-subtle bg-elevated p-3.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-ink-muted">
                  <TrendingUp className="h-3.5 w-3.5 text-brand" />
                  Nifty 500 scan
                </div>
                {loadingScan && (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-brand" />
                )}
              </div>
              <div className="mt-1 flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                <span className="text-2xl font-extrabold tracking-tight text-bull">
                  {loadingScan ? "…" : scanSummary.buy}
                </span>
                <span className="text-xs font-semibold text-ink-secondary">
                  BUY signals · score ≥ 70
                </span>
              </div>
              <div className="mt-1 text-[11px] text-ink-muted">
                Swing {scanSummary.swing} · Positional {scanSummary.positional} · Both{" "}
                {scanSummary.both}
              </div>
            </div>

            <Link
              href="/sp1"
              className="mt-4 inline-flex items-center gap-1.5 text-xs font-bold text-brand hover:underline"
            >
              See all BUY signals <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>
      </section>

      {/* Infinite stock & index ticker marquee */}
      <TickerMarquee
        indices={indices}
        movers={movers}
        onSelectSymbol={(sym, ex) => openStockDrawer(sym, ex)}
      />

      <div className="mx-auto max-w-[1280px] space-y-8">
        {/* Personal book strip */}
        {activePortfolio && (
          <div className="ph-card flex flex-wrap items-center justify-between gap-4">
            <div>
              <div className="ph-kicker">Your paper book</div>
              <div className="mt-0.5 text-sm font-bold text-ink-primary">
                {activePortfolio.name}
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-6 text-xs">
              <div>
                <span className="text-ink-muted">Available cash </span>
                <span className="font-mono font-bold text-bull">
                  {formatCompactINR(
                    activePortfolio.available_cash ?? activePortfolio.cash_balance
                  )}
                </span>
              </div>
              <Link
                href="/holdings"
                className="inline-flex items-center gap-1 font-bold text-brand hover:underline"
              >
                Open holdings <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          </div>
        )}

        {/* Market pulse cards */}
        <section>
          <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
            <div>
              <div className="ph-kicker">Last session · {sessionDate}</div>
              <h2 className="mt-1 text-xl font-extrabold tracking-tight">
                Market pulse for swing &amp; positional traders
              </h2>
            </div>
            <button
              type="button"
              onClick={() => {
                void loadOverview();
                void loadScan();
              }}
              disabled={loadingOverview || loadingScan}
              className="inline-flex items-center gap-1.5 rounded-lg border border-subtle bg-surface px-3 py-1.5 text-xs font-semibold text-ink-secondary transition hover:border-brand/50 hover:text-brand disabled:opacity-50"
            >
              <RefreshCw
                className={cn(
                  "h-3.5 w-3.5",
                  (loadingOverview || loadingScan) && "animate-spin"
                )}
              />
              Refresh
            </button>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {/* Animated Fear & Greed SVG Gauge */}
            <div className="vtl-enter sm:col-span-2 lg:col-span-1" style={{ ["--d" as string]: 1 }}>
              <MarketMoodGauge
                score={mood.score}
                label={mood.label}
                loading={loadingOverview}
                factors={mood.factors}
              />
            </div>

            {/* BUY signals */}
            <div className="ph-card vtl-enter" style={{ ["--d" as string]: 2 }}>
              <div className="flex items-center justify-between">
                <span className="ph-kicker">S&amp;P1 BUY signals</span>
                <Sparkles className="h-4 w-4 text-brand" />
              </div>
              <div className="mt-3 flex items-baseline gap-2">
                <span className="text-3xl font-extrabold tracking-tight text-bull">
                  {loadingScan ? "—" : scanSummary.buy}
                </span>
                <span className="text-xs font-semibold text-ink-muted">
                  of {loadingScan ? "…" : scanSummary.scanned.toLocaleString("en-IN")} scanned
                </span>
              </div>
              <p className="mt-2 text-[11px] leading-relaxed text-ink-muted">
                Stocks passing the S&amp;P1 threshold of 70 on Technical + Stock Mood at
                the latest close.
              </p>
              <Link
                href="/sp1"
                className="mt-3 inline-flex items-center gap-1 text-xs font-bold text-brand hover:underline"
              >
                Open screener <ArrowUpRight className="h-3.5 w-3.5" />
              </Link>
            </div>

            {/* Horizon split */}
            <div className="ph-card">
              <div className="flex items-center justify-between">
                <span className="ph-kicker">Horizon split</span>
                <Activity className="h-4 w-4 text-brand" />
              </div>
              {[
                { label: "Swing", value: scanSummary.swing, pct: scanSummary.swingPct, bar: "bg-amber-500" },
                { label: "Positional", value: scanSummary.positional, pct: scanSummary.posPct, bar: "bg-sky-500" },
                { label: "Both", value: scanSummary.both, pct: scanSummary.bothPct, bar: "bg-emerald-500" },
              ].map((row) => (
                <div key={row.label} className="mt-3">
                  <div className="flex items-center justify-between text-[11px] font-semibold">
                    <span className="text-ink-secondary">{row.label}</span>
                    <span className="font-mono text-ink-primary">
                      {loadingScan ? "…" : row.value}
                    </span>
                  </div>
                  <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-elevated">
                    <div
                      className={cn("h-full rounded-full transition-all", row.bar)}
                      style={{ width: `${loadingScan ? 0 : row.pct}%` }}
                    />
                  </div>
                </div>
              ))}
              <p className="mt-3 text-[11px] leading-relaxed text-ink-muted">
                A stock can qualify for swing, positional, or both horizons.
              </p>
            </div>

            {/* Movers */}
            <div className="ph-card">
              <div className="flex items-center justify-between">
                <span className="ph-kicker">Liquid movers</span>
                <TrendingUp className="h-4 w-4 text-brand" />
              </div>
              <div className="mt-2 space-y-1">
                {loadingOverview && movers.length === 0 && (
                  <div className="flex items-center gap-2 py-5 text-xs text-ink-muted">
                    <Loader2 className="h-3.5 w-3.5 animate-spin text-brand" />
                    Loading movers…
                  </div>
                )}
                {[...gainers.slice(0, 2), ...losers.slice(0, 2)].map((m) => {
                  const chg = toNum(m.change_pct);
                  return (
                    <div
                      key={m.symbol}
                      className="flex items-center justify-between border-t border-subtle py-1.5 first:border-t-0"
                    >
                      <div className="min-w-0">
                        <div className="truncate font-mono text-[11px] font-bold text-ink-primary">
                          {m.symbol}
                        </div>
                        <div className="truncate text-[10px] text-ink-muted">
                          {m.company_name}
                        </div>
                      </div>
                      <span
                        className={cn(
                          "shrink-0 rounded-full px-2 py-0.5 font-mono text-[10px] font-bold",
                          chg >= 0
                            ? "bg-emerald-500/15 text-bull"
                            : "bg-rose-500/15 text-bear"
                        )}
                      >
                        {signedPct(chg)}
                      </span>
                    </div>
                  );
                })}
                {!loadingOverview && movers.length === 0 && (
                  <p className="py-3 text-xs text-ink-muted">
                    Movers are temporarily unavailable.
                  </p>
                )}
              </div>
              <Link
                href="/markets"
                className="mt-2 inline-flex items-center gap-1 text-xs font-bold text-brand hover:underline"
              >
                Market overview <ArrowUpRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          </div>
        </section>

        {/* Rule-based Market Stories carousel */}
        <div className="vtl-enter" style={{ ["--d" as string]: 4 }}>
          <MarketStoriesCarousel
            moodScore={mood.score}
            moodLabel={mood.label}
            indices={indices}
            movers={movers}
            scan={scan}
            onSelectSymbol={(sym, ex) => openStockDrawer(sym, ex)}
          />
        </div>

        {/* Animated Money Flow & Fastest Movers + Follow the Money */}
        <MoneyFlowAndMovers
          movers={movers}
          hits={scan?.items ?? []}
          asOfSession={asOfSession}
          onSelectSymbol={(sym, ex, hit) => openStockDrawer(sym, ex, hit)}
        />
        <FollowTheMoney
          indices={indices}
          movers={movers}
          hits={scan?.items ?? []}
          asOfSession={asOfSession}
          onSelectSymbol={(sym, ex, hit) => openStockDrawer(sym, ex, hit)}
        />

        {/* Detected EOD Market Events */}
        <LiveEventsCard
          hits={scan?.items ?? []}
          asOfSession={asOfSession}
          onSelectSymbol={(sym, ex, hit) => openStockDrawer(sym, ex, hit)}
        />

        {/* FII/DII Flows + Global Indices & Macro */}
        <FiiDiiPanel />
        <GlobalMacroPanel />

        {/* Permitted Market & Stock News */}
        <LiveMarketNews limit={8} />

        {/* Top screens */}
        <section>
          <div className="mb-4">
            <div className="ph-kicker">Swing &amp; positional toolkit</div>
            <h2 className="mt-1 text-xl font-extrabold tracking-tight">
              Top screens &amp; tools
            </h2>
            <p className="mt-1 text-xs text-ink-muted">
              Everything here is built for multi-day swing and positional holding periods.
            </p>
          </div>
          <div className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
            {SCREEN_TILES.map((tile) => {
              const Icon = tile.icon;
              return (
                <Link
                  key={tile.href}
                  href={tile.href}
                  className={cn(
                    "group rounded-2xl p-4 transition duration-200 hover:-translate-y-1 hover:shadow-[0_14px_28px_rgba(10,31,68,0.14)]",
                    tile.tileBg
                  )}
                >
                  <div className="mb-3 flex items-start justify-between">
                    <span
                      className={cn(
                        "flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br text-white transition group-hover:-rotate-6 group-hover:scale-105",
                        tile.iconGradient
                      )}
                    >
                      <Icon className="h-5 w-5" />
                    </span>
                    <span
                      className={cn(
                        "rounded-full bg-white/70 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide dark:bg-black/20",
                        tile.tileText
                      )}
                    >
                      {tile.badge}
                    </span>
                  </div>
                  <div className={cn("text-sm font-extrabold tracking-tight", tile.tileText)}>
                    {tile.title}
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-ink-secondary">
                    {tile.description}
                  </p>
                  <div
                    className={cn(
                      "mt-3 inline-flex items-center gap-1 text-xs font-bold",
                      tile.tileText
                    )}
                  >
                    {tile.href === "/sp1" && !loadingScan
                      ? `${scanSummary.buy} signals now`
                      : tile.href === "/sp2"
                        ? "Analyse a stock"
                        : "Open tool"}
                    <ArrowRight className="h-3.5 w-3.5 transition group-hover:translate-x-0.5" />
                  </div>
                </Link>
              );
            })}
          </div>
        </section>

        {/* Today's BUY signals preview */}
        <section className="ph-card p-0">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-subtle px-5 py-4">
            <div>
              <div className="flex items-center gap-2">
                <TrendingUp className="h-4 w-4 text-bull" />
                <h2 className="text-base font-extrabold tracking-tight">
                  BUY Signal Stocks
                </h2>
                {scan && (
                  <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-bold text-bull">
                    {scan.buy_count} signals
                  </span>
                )}
              </div>
              <p className="mt-0.5 text-xs text-ink-muted">
                {asOfSession
                  ? `As of session ${asOfSession} · score ≥ 70 · Nifty 500`
                  : "Nifty 500 · score ≥ 70 · swing & positional"}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <GlidingTabs
                ariaLabel="Sort BUY signals"
                value={previewSort}
                onChange={setPreviewSort}
                options={[
                  { value: "score", label: "Score" },
                  { value: "relvol", label: "Vol Surge" },
                  { value: "rr", label: "R:R" },
                  { value: "rs", label: "RS 50d" },
                ]}
              />
              <Link
                href="/sp1"
                className="inline-flex items-center gap-1 rounded-lg bg-brand px-3 py-1.5 text-xs font-bold text-white transition hover:bg-[#175BB5]"
              >
                Open full screener
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          </div>

          {loadingScan && (
            <div className="flex items-center justify-center gap-2 px-5 py-12 text-xs text-ink-muted">
              <Loader2 className="h-4 w-4 animate-spin text-brand" />
              Scanning Nifty 500 with S&amp;P1 rules…
            </div>
          )}

          {!loadingScan && scanError && !scan && (
            <div className="flex flex-col items-center gap-2 px-5 py-10 text-center text-xs text-ink-muted">
              <p>{scanError}</p>
              <button
                type="button"
                onClick={() => void loadScan()}
                className="rounded-lg bg-brand px-3 py-1.5 text-xs font-bold text-white"
              >
                Retry scan
              </button>
            </div>
          )}

          {!loadingScan && scan && previewItems.length === 0 && (
            <div className="px-5 py-10 text-center text-xs text-ink-muted">
              No stocks matched score ≥ 70 at the latest close. Open the screener to
              lower the minimum score or change the horizon.
            </div>
          )}

          {!loadingScan && previewItems.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[860px] border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-subtle text-[10px] font-bold uppercase tracking-wider text-ink-muted">
                    <th className="px-5 py-2.5">Stock</th>
                    <th className="px-2 py-2.5">Signal</th>
                    <th className="px-2 py-2.5 text-right">Score</th>
                    <th className="px-2 py-2.5 text-right">Close</th>
                    <th className="px-2 py-2.5 text-right">Entry zone</th>
                    <th className="px-2 py-2.5 text-right">Stop-loss</th>
                    <th className="px-2 py-2.5 text-right">Target 1</th>
                    <th className="px-2 py-2.5 text-right">R:R</th>
                    <th className="px-2 py-2.5 text-right">Vol surge</th>
                    <th className="px-5 py-2.5 text-right">RS 50d</th>
                  </tr>
                </thead>
                <tbody>
                  {previewItems.map((item) => (
                    <tr
                      key={item.symbol}
                      className="border-b border-subtle/60 transition last:border-b-0 hover:bg-elevated"
                    >
                      <td className="px-5 py-3">
                        <button
                          type="button"
                          onClick={() => openStockDrawer(item.symbol, item.exchange, item)}
                          className="group block text-left"
                        >
                          <div className="font-mono text-xs font-bold text-ink-primary group-hover:text-brand">
                            {item.symbol}
                          </div>
                          <div className="max-w-[230px] truncate text-[10px] text-ink-muted">
                            {item.company_name}
                            {item.industry ? ` · ${item.industry}` : ""}
                          </div>
                        </button>
                      </td>
                      <td className="px-2 py-3">
                        <span
                          className={cn(
                            "inline-flex rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase",
                            horizonBadgeClass(item.primary_horizon)
                          )}
                        >
                          {item.primary_horizon}
                        </span>
                      </td>
                      <td className="px-2 py-3 text-right font-mono font-bold text-bull">
                        {item.best_score.toFixed(1)}
                      </td>
                      <td className="px-2 py-3 text-right font-mono font-semibold text-ink-primary">
                        {formatINR(item.last_price)}
                      </td>
                      <td className="px-2 py-3 text-right font-mono text-ink-secondary">
                        {item.entry_low.toFixed(1)}–{item.entry_high.toFixed(1)}
                      </td>
                      <td className="px-2 py-3 text-right font-mono text-bear">
                        {formatINR(item.stop_loss)}
                      </td>
                      <td className="px-2 py-3 text-right font-mono text-bull">
                        {formatINR(item.target_1)}
                      </td>
                      <td className="px-2 py-3 text-right font-mono text-ink-primary">
                        1:{item.risk_reward.toFixed(2)}
                      </td>
                      <td className="px-2 py-3 text-right font-mono text-ink-secondary">
                        {item.rel_volume !== null && item.rel_volume !== undefined
                          ? `${item.rel_volume.toFixed(2)}x`
                          : "—"}
                      </td>
                      <td
                        className={cn(
                          "px-5 py-3 text-right font-mono font-semibold",
                          (item.rs_vs_nifty_50d_pct ?? 0) >= 0 ? "text-bull" : "text-bear"
                        )}
                      >
                        {item.rs_vs_nifty_50d_pct !== null &&
                        item.rs_vs_nifty_50d_pct !== undefined
                          ? `${item.rs_vs_nifty_50d_pct >= 0 ? "+" : ""}${item.rs_vs_nifty_50d_pct.toFixed(1)}%`
                          : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {topSectors.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 border-t border-subtle px-5 py-3 text-[11px]">
              <span className="font-bold uppercase tracking-wide text-ink-muted">
                Leading sectors in BUY list
              </span>
              {topSectors.map(([sector, count]) => (
                <span
                  key={sector}
                  className="rounded-full border border-subtle bg-elevated px-2.5 py-0.5 font-semibold text-ink-secondary"
                >
                  {sector} · {count}
                </span>
              ))}
            </div>
          )}
        </section>

        {/* Stock-only Sector Heatmap */}
        <SectorHeatmap
          hits={scan?.items ?? []}
          movers={movers}
          onSelectSymbol={(sym, ex) => openStockDrawer(sym, ex)}
        />

        {/* Movers with inline sparklines */}
        <section className="grid gap-4 lg:grid-cols-2">
          {[
            { title: "Top Gainers", tone: "up" as const, items: gainers, icon: TrendingUp },
            { title: "Top Losers", tone: "down" as const, items: losers, icon: TrendingDown },
          ].map((col) => (
            <div key={col.title} className="ph-card">
              <div className="mb-3 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <col.icon
                    className={cn(
                      "h-4 w-4",
                      col.tone === "up" ? "text-bull" : "text-bear"
                    )}
                  />
                  <h2 className="text-sm font-extrabold tracking-tight">{col.title}</h2>
                </div>
                <Link
                  href="/markets"
                  className="text-xs font-bold text-brand hover:underline"
                >
                  View markets →
                </Link>
              </div>
              {loadingOverview && col.items.length === 0 && (
                <p className="py-4 text-xs text-ink-muted">Loading liquid movers…</p>
              )}
              {!loadingOverview && col.items.length === 0 && (
                <p className="py-4 text-xs text-ink-muted">No movers available.</p>
              )}
              <div className="space-y-0.5">
                {col.items.map((m) => (
                  <button
                    key={m.symbol}
                    type="button"
                    onClick={() => openStockDrawer(m.symbol, m.exchange)}
                    className="flex w-full items-center justify-between gap-3 rounded-lg px-2 py-2 text-left transition hover:bg-elevated"
                  >
                    <div className="flex min-w-0 items-center gap-2.5">
                      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-elevated font-mono text-[10px] font-bold text-ink-secondary">
                        {m.symbol.slice(0, 3)}
                      </span>
                      <div className="min-w-0">
                        <div className="truncate font-mono text-xs font-bold text-ink-primary">
                          {m.symbol}
                        </div>
                        <div className="truncate text-[10px] text-ink-muted">
                          {m.company_name}
                        </div>
                      </div>
                    </div>
                    <MiniSparkline
                      changePct={toNum(m.change_pct)}
                      seed={m.symbol}
                      width={58}
                      height={20}
                      className="hidden sm:block"
                    />
                    <div className="shrink-0 text-right">
                      <div className="font-mono text-xs font-bold text-ink-primary">
                        {formatINR(m.last_price)}
                      </div>
                      <div
                        className={cn(
                          "font-mono text-[11px] font-bold",
                          toNum(m.change_pct) >= 0 ? "text-bull" : "text-bear"
                        )}
                      >
                        {signedPct(toNum(m.change_pct))}
                      </div>
                    </div>
                  </button>
                ))}
              </div>
            </div>
          ))}
        </section>

        {/* Free client-side Swing & Positional Position Size Calculator */}
        <PositionSizeCalculator
          prefill={calcPrefill}
          defaultCapital={
            activePortfolio
              ? Math.max(50000, Math.round(toNum(activePortfolio.available_cash ?? activePortfolio.cash_balance)))
              : 500000
          }
        />

        {/* Horizons explainer */}
        <section>
          <div className="mb-4">
            <div className="ph-kicker">Two horizons, one workspace</div>
            <h2 className="mt-1 text-xl font-extrabold tracking-tight">
              Which style fits your trade?
            </h2>
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            <div className="ph-card">
              <div className="flex items-center gap-2">
                <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-amber-500/15 text-warn">
                  <Clock className="h-4 w-4" />
                </span>
                <div>
                  <div className="text-sm font-extrabold">Swing · 2–15 sessions</div>
                  <div className="text-[11px] text-ink-muted">Momentum with a tight risk plan</div>
                </div>
              </div>
              <ul className="mt-4 space-y-2 text-xs text-ink-secondary">
                <li className="flex gap-2"><CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-bull" /> Price above EMA20 / EMA50 with bullish Supertrend.</li>
                <li className="flex gap-2"><CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-bull" /> RSI(14) typically healthy between 55 and 70; MACD supportive.</li>
                <li className="flex gap-2"><CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-bull" /> Entry near EMA20 or a shallow pullback, stop below the setup low.</li>
              </ul>
              <Link href="/sp1" className="mt-4 inline-flex items-center gap-1 text-xs font-bold text-brand hover:underline">
                Scan for swing BUY signals <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
            <div className="ph-card">
              <div className="flex items-center gap-2">
                <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-sky-500/15 text-sky-600 dark:text-sky-300">
                  <ShieldCheck className="h-4 w-4" />
                </span>
                <div>
                  <div className="text-sm font-extrabold">Positional · weeks to months</div>
                  <div className="text-[11px] text-ink-muted">Trend &amp; relative strength leadership</div>
                </div>
              </div>
              <ul className="mt-4 space-y-2 text-xs text-ink-secondary">
                <li className="flex gap-2"><CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-bull" /> Price above EMA50 and EMA200; 50-day relative strength vs Nifty.</li>
                <li className="flex gap-2"><CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-bull" /> Wider ATR-based stop below the 50-day EMA or structure low.</li>
                <li className="flex gap-2"><CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-bull" /> Targets at the 52-week high and beyond with a 1:3 base risk-reward.</li>
              </ul>
              <Link href="/sp2" className="mt-4 inline-flex items-center gap-1 text-xs font-bold text-brand hover:underline">
                Check a positional signal <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          </div>
        </section>

        {/* Three steps */}
        <section>
          <div className="mb-4">
            <div className="ph-kicker">How it works</div>
            <h2 className="mt-1 text-xl font-extrabold tracking-tight">
              Find a stock, test the idea, practise it
            </h2>
          </div>
          <div className="grid gap-4 md:grid-cols-3">
            {[
              {
                step: "1",
                title: "Find",
                desc: "Run the S&P1 screener to rank Nifty 500 stocks by Technical + Stock Mood and filter for score ≥ 70. Each hit is tagged Swing, Positional or Both.",
                href: "/sp1",
                cta: "Run the screener",
                icon: Sparkles,
              },
              {
                step: "2",
                title: "Plan & test",
                desc: "Every signal includes an entry zone, stop-loss, two targets and reward-to-risk. Stress-test the idea in Backtesting with brokerage, STT and slippage included.",
                href: "/backtest",
                cta: "Open backtesting",
                icon: FlaskConical,
              },
              {
                step: "3",
                title: "Practise",
                desc: "Enter the setup on the Paper Trading Desk with virtual money, log your thesis in the Journal and review win rate and drawdown in Analytics.",
                href: "/desk",
                cta: "Open paper desk",
                icon: CandlestickChart,
              },
            ].map((s) => (
              <div key={s.step} className="ph-card relative overflow-hidden">
                <div className="absolute right-4 top-3 text-5xl font-extrabold text-elevated">
                  {s.step}
                </div>
                <div className="relative">
                  <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand/10 text-brand">
                    <s.icon className="h-5 w-5" />
                  </span>
                  <h3 className="mt-3 text-sm font-extrabold tracking-tight">
                    {s.step}. {s.title}
                  </h3>
                  <p className="mt-1.5 text-xs leading-relaxed text-ink-secondary">{s.desc}</p>
                  <Link
                    href={s.href}
                    className="mt-3 inline-flex items-center gap-1 text-xs font-bold text-brand hover:underline"
                  >
                    {s.cta} <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* FAQ */}
        <section className="ph-card">
          <div className="ph-kicker">Common questions</div>
          <h2 className="mb-3 mt-1 text-lg font-extrabold tracking-tight">
            Swing &amp; positional screener FAQ
          </h2>
          <div className="divide-y divide-subtle">
            {[
              {
                q: "What does the S&P1 screener cover?",
                a: "It scans the Nifty 500 universe daily OHLCV bars with the S&P1 Technical and Stock Mood rules, then lists stocks scoring at or above your minimum threshold (default 70). Opens at the latest close, not intraday.",
              },
              {
                q: "Is this only for swing and positional trading?",
                a: "Yes. The workspace, screeners, backtests and paper trading are organised around swing (2–15 sessions) and positional (weeks to months) horizons. There are no intraday, F&O or options modules.",
              },
              {
                q: "Where do entry, stop-loss and targets come from?",
                a: "They are calculated deterministically from price, ATR(14), EMA structure and recent swing highs/lows for each horizon. They are planning references, not predictions.",
              },
              {
                q: "Do you give buy or sell tips?",
                a: "No. Vijay TradeLab is an educational research and paper-trading tool, not a SEBI-registered investment adviser or research analyst. Verify data and do your own research before trading.",
              },
            ].map((item) => (
              <details key={item.q} className="group py-3">
                <summary className="flex cursor-pointer list-none items-center justify-between gap-3 text-xs font-bold text-ink-primary">
                  {item.q}
                  <span className="text-brand transition group-open:rotate-45">+</span>
                </summary>
                <p className="mt-2 max-w-3xl text-xs leading-relaxed text-ink-secondary">
                  {item.a}
                </p>
              </details>
            ))}
          </div>
        </section>

        {/* CTA band */}
        <section className="ph-join-band flex flex-wrap items-center justify-between gap-5 rounded-2xl px-6 py-7 text-white sm:px-8">
          <div>
            <div className="text-[11px] font-bold uppercase tracking-wider text-gold">
              Free · No card needed
            </div>
            <h2 className="mt-1 text-xl font-extrabold tracking-tight sm:text-2xl">
              Find a stock, test the idea, practise it with virtual money.
            </h2>
            <p className="mt-1 text-xs text-[#D5E1F5]">
              Built only for swing and positional traders. Educational information, not investment advice.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Link
              href="/sp1"
              className="inline-flex items-center gap-1.5 rounded-xl bg-gold px-4 py-2.5 text-xs font-extrabold text-navy transition hover:bg-[#ffd87f]"
            >
              <Sparkles className="h-4 w-4" />
              Run Swing Screener
            </Link>
            <Link
              href="/desk"
              className="inline-flex items-center gap-1.5 rounded-xl border border-white/40 px-4 py-2.5 text-xs font-bold text-white transition hover:border-white hover:bg-white/10"
            >
              <BarChart3 className="h-4 w-4" />
              Paper trade
            </Link>
          </div>
        </section>
      </div>

      {/* Right-side slide-over stock quick preview drawer */}
      <StockQuickDrawer
        stock={drawerStock}
        onClose={() => setDrawerStock(null)}
        onUseInCalculator={handleUseInCalculator}
      />
    </div>
  );
}
