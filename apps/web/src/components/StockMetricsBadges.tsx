"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import type { StockMetricsResponse } from "@/types/api";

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

export function StockMetricsBadges({
  symbol,
  className,
}: {
  symbol: string;
  className?: string;
}) {
  const [metrics, setMetrics] = useState<StockMetricsResponse | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const clean = (symbol || "").trim().toUpperCase();
    if (!clean) {
      setMetrics(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    quantApi
      .getStockMetrics(clean)
      .then((res) => {
        if (!cancelled) setMetrics(res);
      })
      .catch(() => {
        if (!cancelled) setMetrics(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [symbol]);

  if (!symbol) return null;
  if (loading && !metrics) {
    return (
      <span className={cn("text-[10px] font-medium text-ink-muted", className)}>
        Loading swing metrics…
      </span>
    );
  }
  if (!metrics || !metrics.found) return null;

  const stage = metrics.stage;
  const stageCls =
    stage === 2
      ? "border-emerald-500/30 bg-emerald-500/15 text-bull"
      : stage === 4
        ? "border-rose-500/30 bg-rose-500/15 text-bear"
        : stage === 3
          ? "border-amber-500/30 bg-amber-500/15 text-warn"
          : "border-subtle bg-elevated text-ink-secondary";

  const mainScreens = (metrics.matched_screens ?? []).filter((s) => s !== "convergence");

  return (
    <span
      className={cn(
        "inline-flex flex-wrap items-center gap-1.5 text-[10px] font-semibold",
        className
      )}
      title="Swing & positional metrics computed from cached daily OHLCV"
    >
      {stage && (
        <span className={cn("rounded-full border px-2 py-0.5", stageCls)}>
          {metrics.stage_label || `Stage ${stage}`}
        </span>
      )}
      {metrics.rs_rating !== null && metrics.rs_rating !== undefined && (
        <span
          className={cn(
            "rounded-full border px-2 py-0.5 font-mono",
            metrics.rs_rating >= 80
              ? "border-emerald-500/30 bg-emerald-500/15 text-bull"
              : "border-subtle bg-elevated text-ink-secondary"
          )}
        >
          RS {Math.round(metrics.rs_rating)}
        </span>
      )}
      {metrics.vcp_contractions >= 2 && (
        <span className="rounded-full border border-violet-500/30 bg-violet-500/10 px-2 py-0.5 text-violet-700 dark:text-violet-300">
          VCP {metrics.vcp_contractions} falls
          {metrics.base_quality_score !== null &&
          metrics.base_quality_score !== undefined
            ? ` · Q${Math.round(metrics.base_quality_score)}`
            : ""}
        </span>
      )}
      {metrics.dist_from_52w_high_pct !== null &&
        metrics.dist_from_52w_high_pct !== undefined && (
          <span className="rounded-full border border-subtle bg-elevated px-2 py-0.5 font-mono text-ink-secondary">
            {metrics.dist_from_52w_high_pct.toFixed(1)}% from 52W high
          </span>
        )}
      {metrics.volume_dryup && (
        <span className="rounded-full border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 text-sky-700 dark:text-sky-300">
          Volume dry-up
        </span>
      )}
      {mainScreens.slice(0, 3).map((sid) => (
        <Link
          key={sid}
          href={`/screens?screen=${encodeURIComponent(sid)}`}
          className="rounded-full border border-brand/30 bg-brand/10 px-2 py-0.5 text-brand hover:bg-brand/20"
        >
          {SCREEN_LABELS[sid] ?? sid}
        </Link>
      ))}
    </span>
  );
}
