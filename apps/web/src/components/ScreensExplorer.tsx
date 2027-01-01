"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Activity,
  ArrowRight,
  ArrowUpRight,
  Award,
  BarChart3,
  Gauge,
  GitCompare,
  Layers,
  LineChart,
  Loader2,
  RefreshCw,
  Search,
  Sparkles,
  Target,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { CopyTickerButton } from "@/components/CopyTickerButton";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatINR } from "@/lib/format";
import type {
  ScreenId,
  ScreenResultResponse,
  ScreensOverviewResponse,
  ScreenStock,
  Sp1UniverseId,
} from "@/types/api";

const UNIVERSE_OPTIONS: Array<{ id: Sp1UniverseId; label: string }> = [
  { id: "nifty500", label: "Nifty 500" },
  { id: "total_market_750", label: "Nifty Total Market (750)" },
  { id: "smallcap_250", label: "Nifty Smallcap 250" },
  { id: "smallcap_500", label: "Nifty Smallcap 500" },
  { id: "microcap_250", label: "Nifty Microcap 250" },
  { id: "all_nse_eq", label: "All NSE Equity (EQ)" },
];

const SCREEN_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  stage2: TrendingUp,
  swing_pullback: Activity,
  breakout_55d: ArrowUpRight,
  vcp_base: Target,
  high_52w: Award,
  volume_shockers: BarChart3,
  rs_leaders: Sparkles,
  rsi_screen: Gauge,
  supertrend: LineChart,
  macd_cross: GitCompare,
  ma_cross: GitCompare,
  breakdown: TrendingDown,
  convergence: Layers,
};

const VALID_SCREEN_IDS: ScreenId[] = [
  "stage2",
  "swing_pullback",
  "breakout_55d",
  "vcp_base",
  "high_52w",
  "volume_shockers",
  "rs_leaders",
  "rsi_screen",
  "supertrend",
  "macd_cross",
  "ma_cross",
  "breakdown",
  "convergence",
];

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

function fmt(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return v.toFixed(digits);
}

function fmtSigned(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(digits)}%`;
}

function fmtCr(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return `₹${v >= 100 ? v.toFixed(0) : v.toFixed(1)} Cr`;
}

function toneFor(v: number | null | undefined): string {
  if (v === null || v === undefined) return "text-ink-muted";
  return v >= 0 ? "text-bull" : "text-bear";
}

function RsPill({ value }: { value?: number | null }) {
  if (value === null || value === undefined) {
    return <span className="text-ink-muted">—</span>;
  }
  const r = Math.round(value);
  const cls =
    r >= 90
      ? "bg-emerald-500/15 text-bull border-emerald-500/30"
      : r >= 80
        ? "bg-sky-500/15 text-sky-700 dark:text-sky-300 border-sky-500/30"
        : "bg-elevated text-ink-secondary border-subtle";
  return (
    <span
      className={cn(
        "inline-flex min-w-[2.4rem] justify-center rounded-full border px-2 py-0.5 font-mono text-[10px] font-bold",
        cls
      )}
    >
      {r}
    </span>
  );
}

function StagePill({ stage, label }: { stage?: number | null; label?: string }) {
  if (!stage) return <span className="text-ink-muted">—</span>;
  const cls =
    stage === 2
      ? "bg-emerald-500/15 text-bull border-emerald-500/30"
      : stage === 4
        ? "bg-rose-500/15 text-bear border-rose-500/30"
        : stage === 3
          ? "bg-amber-500/15 text-warn border-amber-500/30"
          : "bg-elevated text-ink-secondary border-subtle";
  return (
    <span
      className={cn(
        "inline-flex rounded-full border px-2 py-0.5 text-[10px] font-bold whitespace-nowrap",
        cls
      )}
      title={label || `Stage ${stage}`}
    >
      Stage {stage}
    </span>
  );
}

function columnsFor(screenId: string): string[] {
  switch (screenId) {
    case "stage2":
      return ["1M", "3M", "52W High", "RSI", "Since"];
    case "swing_pullback":
      return ["From 20-EMA", "From 50-EMA", "1M", "RSI", "10D Swing Low"];
    case "breakout_55d":
      return ["55D High", "Above High", "Vol vs 50D", "Traded Value", "Day"];
    case "vcp_base":
      return ["Falls", "Last Fall", "Pivot", "Under Pivot", "Vol Dry-up", "Quality"];
    case "high_52w":
      return ["52W High", "From High", "Held Old High", "Vol vs 50D", "3M"];
    case "volume_shockers":
      return ["Vol vs 50D", "Traded Value", "Day", "1M", "RS"];
    case "rs_leaders":
      return ["RS", "3M", "12M", "Stage", "52W High"];
    case "rsi_screen":
      return ["RSI(14)", "State", "Day", "1M", "RS"];
    case "supertrend":
      return ["Signal", "Day", "RSI", "Vol vs 50D", "RS"];
    case "macd_cross":
      return ["Signal", "MACD Hist", "Vol vs 50D", "RSI", "RS"];
    case "ma_cross":
      return ["Signal", "3M", "Vol vs 50D", "RSI", "RS"];
    case "breakdown":
      return ["1M", "RSI", "RS", "Flag", "52W High"];
    case "convergence":
      return ["Matched", "Day", "RS", "RSI", "Vol vs 50D"];
    default:
      return [];
  }
}

function renderCells(item: ScreenStock, screenId: string): React.ReactNode {
  switch (screenId) {
    case "stage2":
      return (
        <>
          <td className={cn("px-2 py-3 text-right font-mono", toneFor(item.return_1m_pct))}>
            {fmtSigned(item.return_1m_pct)}
          </td>
          <td className={cn("px-2 py-3 text-right font-mono", toneFor(item.return_3m_pct))}>
            {fmtSigned(item.return_3m_pct)}
          </td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">
            {fmtSigned(item.dist_from_52w_high_pct === null || item.dist_from_52w_high_pct === undefined ? null : -item.dist_from_52w_high_pct)}
          </td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">{fmt(item.rsi14)}</td>
          <td className="px-2 py-3 text-right font-mono text-[11px] text-ink-muted">
            {item.stage2_since || "—"}
          </td>
        </>
      );
    case "swing_pullback":
      return (
        <>
          <td className={cn("px-2 py-3 text-right font-mono font-semibold", toneFor(item.dist_from_ema20_pct))}>
            {fmtSigned(item.dist_from_ema20_pct)}
          </td>
          <td className={cn("px-2 py-3 text-right font-mono", toneFor(item.dist_from_ema50_pct))}>
            {fmtSigned(item.dist_from_ema50_pct)}
          </td>
          <td className={cn("px-2 py-3 text-right font-mono", toneFor(item.return_1m_pct))}>
            {fmtSigned(item.return_1m_pct)}
          </td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">{fmt(item.rsi14)}</td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">
            {item.swing_low_10d !== null && item.swing_low_10d !== undefined
              ? formatINR(item.swing_low_10d)
              : "—"}
          </td>
        </>
      );
    case "breakout_55d":
      return (
        <>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">
            {item.breakout_high !== null && item.breakout_high !== undefined
              ? formatINR(item.breakout_high)
              : "—"}
          </td>
          <td className={cn("px-2 py-3 text-right font-mono font-semibold", toneFor(item.breakout_above_pct))}>
            {fmtSigned(item.breakout_above_pct)}
          </td>
          <td className="px-2 py-3 text-right font-mono">
            <span className="inline-flex items-center gap-1.5">
              {item.breakout_strong_volume && (
                <span className="rounded-full bg-emerald-500/15 px-1.5 py-0.5 text-[9px] font-bold uppercase text-bull">
                  Strong
                </span>
              )}
              <span className={item.breakout_strong_volume ? "font-bold text-bull" : "text-ink-secondary"}>
                {fmt(item.rel_volume_50d, 2)}×
              </span>
            </span>
          </td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">
            {fmtCr(item.traded_value_cr)}
          </td>
          <td className={cn("px-2 py-3 text-right font-mono", toneFor(item.day_change_pct))}>
            {fmtSigned(item.day_change_pct, 2)}
          </td>
        </>
      );
    case "vcp_base":
      return (
        <>
          <td className="px-2 py-3 text-right font-mono font-bold text-ink-primary">
            {item.vcp_contractions}
          </td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">
            {fmt(item.vcp_last_fall_pct)}%
          </td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">
            {item.vcp_pivot !== null && item.vcp_pivot !== undefined
              ? formatINR(item.vcp_pivot)
              : "—"}
          </td>
          <td
            className={cn(
              "px-2 py-3 text-right font-mono font-semibold",
              (item.dist_from_pivot_pct ?? 0) >= 0 ? "text-bull" : "text-ink-secondary"
            )}
          >
            {fmtSigned(item.dist_from_pivot_pct)}
          </td>
          <td className="px-2 py-3 text-right">
            <span
              className={cn(
                "inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold",
                item.volume_dryup ? "bg-emerald-500/15 text-bull" : "bg-elevated text-ink-muted"
              )}
            >
              {item.volume_dryup ? "Dry-up" : "Normal"}
            </span>
          </td>
          <td className="px-2 py-3 text-right font-mono font-bold text-brand">
            {fmt(item.base_quality_score, 0)}
          </td>
        </>
      );
    case "high_52w":
      return (
        <>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">
            {item.high52 !== null && item.high52 !== undefined ? formatINR(item.high52) : "—"}
          </td>
          <td className="px-2 py-3 text-right font-mono font-semibold text-ink-primary">
            {fmt(item.dist_from_52w_high_pct)}%
          </td>
          <td className="px-2 py-3 text-right">
            <span
              className={cn(
                "inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold",
                item.closed_above_old_high
                  ? "bg-emerald-500/15 text-bull"
                  : item.touched_52w_high
                    ? "bg-amber-500/15 text-warn"
                    : "bg-elevated text-ink-muted"
              )}
            >
              {item.closed_above_old_high ? "Held" : item.touched_52w_high ? "Touched" : "Near"}
            </span>
          </td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">
            {fmt(item.rel_volume_50d, 2)}×
          </td>
          <td className={cn("px-2 py-3 text-right font-mono", toneFor(item.return_3m_pct))}>
            {fmtSigned(item.return_3m_pct)}
          </td>
        </>
      );
    case "volume_shockers":
      return (
        <>
          <td className="px-2 py-3 text-right font-mono font-bold text-amber-600 dark:text-amber-400">
            {fmt(item.rel_volume_50d, 2)}×
          </td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">
            {fmtCr(item.traded_value_cr)}
          </td>
          <td className={cn("px-2 py-3 text-right font-mono font-semibold", toneFor(item.day_change_pct))}>
            {fmtSigned(item.day_change_pct, 2)}
          </td>
          <td className={cn("px-2 py-3 text-right font-mono", toneFor(item.return_1m_pct))}>
            {fmtSigned(item.return_1m_pct)}
          </td>
          <td className="px-2 py-3 text-right">
            <RsPill value={item.rs_rating} />
          </td>
        </>
      );
    case "rs_leaders":
      return (
        <>
          <td className="px-2 py-3 text-right">
            <RsPill value={item.rs_rating} />
          </td>
          <td className={cn("px-2 py-3 text-right font-mono", toneFor(item.return_3m_pct))}>
            {fmtSigned(item.return_3m_pct)}
          </td>
          <td className={cn("px-2 py-3 text-right font-mono", toneFor(item.return_12m_pct))}>
            {fmtSigned(item.return_12m_pct)}
          </td>
          <td className="px-2 py-3 text-right">
            <StagePill stage={item.stage} label={item.stage_label} />
          </td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">
            {fmt(item.dist_from_52w_high_pct)}%
          </td>
        </>
      );
    case "rsi_screen":
      return (
        <>
          <td className="px-2 py-3 text-right font-mono font-bold text-ink-primary">
            {fmt(item.rsi14)}
          </td>
          <td className="px-2 py-3 text-right">
            <span
              className={cn(
                "inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold",
                item.rsi_state === "Oversold"
                  ? "bg-rose-500/15 text-bear"
                  : "bg-amber-500/15 text-warn"
              )}
            >
              {item.rsi_state || "—"}
            </span>
          </td>
          <td className={cn("px-2 py-3 text-right font-mono", toneFor(item.day_change_pct))}>
            {fmtSigned(item.day_change_pct, 2)}
          </td>
          <td className={cn("px-2 py-3 text-right font-mono", toneFor(item.return_1m_pct))}>
            {fmtSigned(item.return_1m_pct)}
          </td>
          <td className="px-2 py-3 text-right">
            <RsPill value={item.rs_rating} />
          </td>
        </>
      );
    case "supertrend":
      return (
        <>
          <td className="px-2 py-3">
            <span className="inline-flex rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-bold text-bull">
              Bullish flip
            </span>
          </td>
          <td className={cn("px-2 py-3 text-right font-mono", toneFor(item.day_change_pct))}>
            {fmtSigned(item.day_change_pct, 2)}
          </td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">{fmt(item.rsi14)}</td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">
            {fmt(item.rel_volume_50d, 2)}×
          </td>
          <td className="px-2 py-3 text-right">
            <RsPill value={item.rs_rating} />
          </td>
        </>
      );
    case "macd_cross":
      return (
        <>
          <td className="px-2 py-3">
            <span className="inline-flex rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-bold text-bull">
              Bullish cross
            </span>
          </td>
          <td className={cn("px-2 py-3 text-right font-mono", toneFor(item.macd_hist))}>
            {item.macd_hist !== null && item.macd_hist !== undefined
              ? item.macd_hist.toFixed(3)
              : "—"}
          </td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">
            {fmt(item.rel_volume_50d, 2)}×
          </td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">{fmt(item.rsi14)}</td>
          <td className="px-2 py-3 text-right">
            <RsPill value={item.rs_rating} />
          </td>
        </>
      );
    case "ma_cross":
      return (
        <>
          <td className="px-2 py-3">
            <span
              className={cn(
                "inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold whitespace-nowrap",
                item.ma_cross_signal?.startsWith("Golden") || item.ma_cross_signal?.includes("Bullish")
                  ? "bg-emerald-500/15 text-bull"
                  : "bg-rose-500/15 text-bear"
              )}
            >
              {item.ma_cross_signal || "—"}
            </span>
          </td>
          <td className={cn("px-2 py-3 text-right font-mono", toneFor(item.return_3m_pct))}>
            {fmtSigned(item.return_3m_pct)}
          </td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">
            {fmt(item.rel_volume_50d, 2)}×
          </td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">{fmt(item.rsi14)}</td>
          <td className="px-2 py-3 text-right">
            <RsPill value={item.rs_rating} />
          </td>
        </>
      );
    case "breakdown":
      return (
        <>
          <td className={cn("px-2 py-3 text-right font-mono font-semibold", toneFor(item.return_1m_pct))}>
            {fmtSigned(item.return_1m_pct)}
          </td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">{fmt(item.rsi14)}</td>
          <td className="px-2 py-3 text-right">
            <RsPill value={item.rs_rating} />
          </td>
          <td className="px-2 py-3 text-right">
            <span
              className={cn(
                "inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold whitespace-nowrap",
                item.failed_breakout
                  ? "bg-rose-500/15 text-bear"
                  : "bg-amber-500/15 text-warn"
              )}
            >
              {item.failed_breakout ? "Failed breakout" : "Below averages"}
            </span>
          </td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">
            {fmt(item.dist_from_52w_high_pct)}%
          </td>
        </>
      );
    case "convergence":
      return (
        <>
          <td className="px-2 py-3">
            <div className="flex flex-wrap justify-end gap-1">
              {(item.matched_screens ?? [])
                .filter((s) => s !== "convergence")
                .map((sid) => (
                  <span
                    key={sid}
                    className="inline-flex rounded-full border border-subtle bg-elevated px-2 py-0.5 text-[9px] font-bold text-ink-secondary whitespace-nowrap"
                  >
                    {SCREEN_LABELS[sid] ?? sid}
                  </span>
                ))}
            </div>
          </td>
          <td className={cn("px-2 py-3 text-right font-mono", toneFor(item.day_change_pct))}>
            {fmtSigned(item.day_change_pct, 2)}
          </td>
          <td className="px-2 py-3 text-right">
            <RsPill value={item.rs_rating} />
          </td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">{fmt(item.rsi14)}</td>
          <td className="px-2 py-3 text-right font-mono text-ink-secondary">
            {fmt(item.rel_volume_50d, 2)}×
          </td>
        </>
      );
    default:
      return null;
  }
}

export function ScreensExplorer() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const urlScreen = searchParams.get("screen") || "stage2";
  const initialScreen: ScreenId = (VALID_SCREEN_IDS as string[]).includes(urlScreen)
    ? (urlScreen as ScreenId)
    : "stage2";

  const [selectedScreen, setSelectedScreen] = useState<ScreenId>(initialScreen);
  const [universe, setUniverse] = useState<Sp1UniverseId>("nifty500");
  const [overview, setOverview] = useState<ScreensOverviewResponse | null>(null);
  const [screenData, setScreenData] = useState<ScreenResultResponse | null>(null);
  const [loadingOverview, setLoadingOverview] = useState(true);
  const [loadingScreen, setLoadingScreen] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filterText, setFilterText] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const cacheRef = useRef<Map<string, ScreenResultResponse>>(new Map());

  // Sync selection when navigating from a query link (e.g. Morning Brief tiles).
  useEffect(() => {
    if ((VALID_SCREEN_IDS as string[]).includes(urlScreen) && urlScreen !== selectedScreen) {
      setSelectedScreen(urlScreen as ScreenId);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [urlScreen]);

  useEffect(() => {
    let cancelled = false;
    setLoadingOverview(true);
    setError(null);
    quantApi
      .getScreensOverview(universe)
      .then((res) => {
        if (!cancelled) setOverview(res);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setOverview(null);
          setError(err instanceof Error ? err.message : "Unable to load daily screens.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingOverview(false);
      });
    return () => {
      cancelled = true;
    };
  }, [universe, reloadKey]);

  useEffect(() => {
    let cancelled = false;
    const key = `${universe}:${selectedScreen}`;
    const cached = cacheRef.current.get(key);
    if (cached && reloadKey === 0) {
      setScreenData(cached);
      setLoadingScreen(false);
      return;
    }
    setLoadingScreen(true);
    setError(null);
    quantApi
      .getScreen(selectedScreen, { universe, limit: 300 })
      .then((res) => {
        if (!cancelled) {
          cacheRef.current.set(key, res);
          setScreenData(res);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setScreenData(null);
          setError(err instanceof Error ? err.message : "Unable to load this screen.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingScreen(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedScreen, universe, reloadKey]);

  const selectScreen = useCallback(
    (id: ScreenId) => {
      setSelectedScreen(id);
      router.replace(`/screens?screen=${encodeURIComponent(id)}`, { scroll: false });
    },
    [router]
  );

  const handleUniverseChange = (next: Sp1UniverseId) => {
    cacheRef.current.clear();
    setUniverse(next);
    setScreenData(null);
    setReloadKey(0);
  };

  const handleRefresh = () => {
    cacheRef.current.clear();
    setReloadKey((k) => k + 1);
  };

  const screenList = overview?.screens ?? [];
  const activeMeta =
    screenData?.screen ?? screenList.find((s) => s.id === selectedScreen) ?? null;

  const filteredItems = useMemo(() => {
    const q = filterText.trim().toLowerCase();
    const items = screenData?.items ?? [];
    if (!q) return items;
    return items.filter((item) =>
      `${item.symbol} ${item.company_name} ${item.industry} ${item.cap_tier}`
        .toLowerCase()
        .includes(q)
    );
  }, [screenData, filterText]);

  const columns = columnsFor(selectedScreen);

  return (
    <div className="mx-auto max-w-[1280px] space-y-5">
      {/* Header */}
      <section className="ph-card">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <div className="ph-kicker">Daily NSE Screens · Swing &amp; Positional</div>
            <h1 className="mt-1 text-2xl font-extrabold tracking-tight">
              Swing &amp; positional screens
            </h1>
            <p className="mt-1 max-w-2xl text-xs leading-relaxed text-ink-muted">
              Every screen is computed from cached daily OHLCV bars after the latest completed
              session. Pick a screen, scan the universe and click any symbol to open its chart.
              {overview?.as_of_session ? ` Updated as of ${overview.as_of_session}.` : ""}
            </p>
          </div>
          <div className="flex flex-wrap items-end gap-2">
            <div>
              <label
                htmlFor="screens-universe"
                className="mb-1 block text-[10px] font-semibold uppercase tracking-wider text-ink-muted"
              >
                Universe
              </label>
              <select
                id="screens-universe"
                value={universe}
                onChange={(e) => handleUniverseChange(e.target.value as Sp1UniverseId)}
                className="input-terminal py-2 pl-2.5 pr-7 text-xs font-semibold"
              >
                {UNIVERSE_OPTIONS.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.label}
                  </option>
                ))}
              </select>
            </div>
            <button
              type="button"
              onClick={handleRefresh}
              disabled={loadingOverview || loadingScreen}
              className="inline-flex items-center gap-1.5 rounded-lg border border-subtle bg-elevated px-3.5 py-2 text-xs font-semibold text-ink-secondary transition hover:border-brand/50 hover:text-brand disabled:opacity-50"
            >
              <RefreshCw
                className={cn("h-3.5 w-3.5", (loadingOverview || loadingScreen) && "animate-spin")}
              />
              Refresh
            </button>
          </div>
        </div>
        {overview && (
          <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-subtle pt-3 text-[11px] text-ink-muted">
            <span>
              <strong className="font-semibold text-ink-secondary">
                {overview.scanned_count.toLocaleString("en-IN")}
              </strong>{" "}
              / {overview.universe_size.toLocaleString("en-IN")} stocks scanned
            </span>
            <span>Universe: {overview.universe_label}</span>
            <span>Source: {overview.data_source}</span>
            {overview.note && <span className="hidden sm:inline">{overview.note}</span>}
          </div>
        )}
      </section>

      {/* Screen tiles */}
      <section>
        {loadingOverview && screenList.length === 0 ? (
          <div className="ph-card flex items-center justify-center gap-2 py-10 text-xs text-ink-muted">
            <Loader2 className="h-4 w-4 animate-spin text-brand" />
            Computing daily screens from cached OHLCV…
          </div>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {screenList.map((s) => {
              const Icon = SCREEN_ICONS[s.id] ?? TrendingUp;
              const active = s.id === selectedScreen;
              return (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => selectScreen(s.id as ScreenId)}
                  className={cn(
                    "group rounded-2xl border p-3.5 text-left transition",
                    active
                      ? "border-brand bg-brand/10 ring-1 ring-brand/40"
                      : "border-subtle bg-surface hover:-translate-y-0.5 hover:border-brand/40 hover:shadow-[0_10px_24px_rgba(10,31,68,0.08)]"
                  )}
                >
                  <div className="flex items-start justify-between gap-2">
                    <span
                      className={cn(
                        "flex h-8 w-8 items-center justify-center rounded-lg",
                        active
                          ? "bg-brand text-white"
                          : "bg-brand/10 text-brand group-hover:bg-brand/15"
                      )}
                    >
                      <Icon className="h-4 w-4" />
                    </span>
                    <span
                      className={cn(
                        "rounded-full px-2 py-0.5 font-mono text-[11px] font-extrabold",
                        active ? "bg-brand text-white" : "bg-elevated text-ink-primary"
                      )}
                    >
                      {s.count}
                    </span>
                  </div>
                  <div className="mt-2 text-xs font-extrabold tracking-tight text-ink-primary">
                    {s.title}
                  </div>
                  <div className="mt-0.5 line-clamp-2 text-[11px] leading-snug text-ink-muted">
                    {s.tagline}
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </section>

      {error && !screenData && (
        <div className="ph-card flex flex-wrap items-center justify-between gap-2 text-xs text-ink-muted">
          <span>{error}</span>
          <button
            type="button"
            onClick={handleRefresh}
            className="rounded-lg bg-brand px-3 py-1.5 text-xs font-bold text-white"
          >
            Retry
          </button>
        </div>
      )}

      {/* Active screen results */}
      <section className="ph-card p-0">
        <div className="border-b border-subtle px-5 py-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="ph-kicker">Screen</div>
              <div className="mt-1 flex flex-wrap items-center gap-2">
                <h2 className="text-lg font-extrabold tracking-tight">
                  {activeMeta?.title ?? selectedScreen}
                </h2>
                <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 font-mono text-[11px] font-bold text-bull">
                  {screenData ? `${screenData.match_count} matches` : "…"}
                </span>
              </div>
              <p className="mt-1 max-w-3xl text-xs leading-relaxed text-ink-secondary">
                {activeMeta && "description" in activeMeta ? activeMeta.description : ""}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted" />
                <input
                  type="text"
                  value={filterText}
                  onChange={(e) => setFilterText(e.target.value)}
                  placeholder="Filter symbol / sector..."
                  aria-label="Filter screen results"
                  className="input-terminal w-48 py-1.5 pl-8 pr-2 text-xs"
                />
              </div>
              <Link
                href="/sp1"
                className="inline-flex items-center gap-1 rounded-lg border border-subtle bg-elevated px-3 py-1.5 text-xs font-semibold text-ink-secondary hover:border-brand/50 hover:text-brand"
              >
                S&amp;P1 screener
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          </div>

          {activeMeta && "rules" in activeMeta && activeMeta.rules.length > 0 && (
            <ul className="mt-3 grid gap-1.5 text-[11px] text-ink-muted sm:grid-cols-2">
              {activeMeta.rules.map((rule) => (
                <li key={rule} className="flex gap-1.5">
                  <span className="mt-[5px] h-1 w-1 shrink-0 rounded-full bg-brand" />
                  <span>{rule}</span>
                </li>
              ))}
            </ul>
          )}
        </div>

        {loadingScreen && (
          <div className="flex items-center justify-center gap-2 px-5 py-12 text-xs text-ink-muted">
            <Loader2 className="h-4 w-4 animate-spin text-brand" />
            Loading {selectedScreen} screen…
          </div>
        )}

        {!loadingScreen && screenData && filteredItems.length === 0 && (
          <div className="px-5 py-10 text-center text-xs text-ink-muted">
            {screenData.match_count === 0
              ? "No stocks matched this screen at the latest close. Try another screen or universe."
              : "No rows match the current text filter."}
          </div>
        )}

        {!loadingScreen && screenData && filteredItems.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[960px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-subtle text-[10px] font-bold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">Stock</th>
                  <th className="px-2 py-2.5 text-right">Close</th>
                  {columns.map((col) => (
                    <th key={col} className="px-2 py-2.5 text-right whitespace-nowrap">
                      {col}
                    </th>
                  ))}
                  <th className="px-5 py-2.5 text-right">Inspect</th>
                </tr>
              </thead>
              <tbody>
                {filteredItems.map((item) => (
                  <tr
                    key={item.symbol}
                    className="border-b border-subtle/60 transition last:border-b-0 hover:bg-elevated"
                  >
                    <td className="px-5 py-3">
                      <Link
                        href={`/chart?symbol=${encodeURIComponent(item.symbol)}&exchange=NSE`}
                        className="group block"
                      >
                        <div className="flex items-center gap-1">
                          <span className="font-mono text-xs font-bold text-ink-primary group-hover:text-brand">
                            {item.symbol}
                          </span>
                          <CopyTickerButton symbol={item.symbol} />
                        </div>
                        <div className="max-w-[230px] truncate text-[10px] text-ink-muted">
                          {item.company_name}
                          {item.industry ? ` · ${item.industry}` : ""}
                        </div>
                        <div className="mt-1 flex flex-wrap items-center gap-1">
                          <span className="rounded-full border border-subtle bg-elevated px-1.5 py-0.5 text-[9px] font-semibold text-ink-muted">
                            {item.cap_tier}
                          </span>
                          {item.stage && <StagePill stage={item.stage} label={item.stage_label} />}
                        </div>
                      </Link>
                    </td>
                    <td className="px-2 py-3 text-right font-mono font-semibold text-ink-primary">
                      {formatINR(item.last_price)}
                    </td>
                    {renderCells(item, selectedScreen)}
                    <td className="px-5 py-3 text-right">
                      <div className="flex flex-col items-end gap-1">
                        <Link
                          href={`/sp1?symbol=${encodeURIComponent(item.symbol)}&exchange=NSE`}
                          className="inline-flex items-center gap-1 rounded-md border border-brand/30 bg-brand/10 px-2 py-1 text-[10px] font-bold text-brand hover:bg-brand/20 whitespace-nowrap"
                        >
                          S&amp;P1
                          <ArrowUpRight className="h-3 w-3" />
                        </Link>
                        <Link
                          href={`/compare?symbols=${encodeURIComponent(item.symbol)}`}
                          className="text-[10px] font-semibold text-ink-muted hover:text-brand"
                        >
                          Compare
                        </Link>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {screenData?.note && (
          <div className="border-t border-subtle px-5 py-3 text-[10px] leading-relaxed text-ink-muted">
            {screenData.note} · {screenData.scanned_count.toLocaleString("en-IN")} of{" "}
            {screenData.universe_size.toLocaleString("en-IN")} {screenData.universe_label} stocks
            scanned. Educational research only — not investment advice.
          </div>
        )}
      </section>
    </div>
  );
}
