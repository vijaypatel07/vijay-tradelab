"use client";

import React, { useMemo } from "react";
import { BellRing, TrendingUp, Volume2, Zap } from "lucide-react";
import { cn } from "@/lib/cn";
import type { Sp1ScreenerHit } from "@/types/api";

interface LiveEventsCardProps {
  hits: Sp1ScreenerHit[];
  asOfSession?: string | null;
  onSelectSymbol?: (symbol: string, exchange: "NSE" | "BSE", hit?: Sp1ScreenerHit) => void;
}

interface DetectedEvent {
  id: string;
  symbol: string;
  exchange: "NSE" | "BSE";
  tag: string;
  detail: string;
  tone: "bull" | "warn" | "brand";
  icon: React.ComponentType<{ className?: string }>;
  hit: Sp1ScreenerHit;
}

export function LiveEventsCard({
  hits,
  asOfSession,
  onSelectSymbol,
}: LiveEventsCardProps) {
  const events = useMemo<DetectedEvent[]>(() => {
    const out: DetectedEvent[] = [];
    for (const h of hits) {
      if (h.rel_volume && h.rel_volume >= 1.5) {
        out.push({
          id: `${h.symbol}-vol`,
          symbol: h.symbol,
          exchange: h.exchange,
          tag: "Volume Expansion",
          detail: `${h.rel_volume.toFixed(2)}× vs 20d avg volume`,
          tone: "warn",
          icon: Volume2,
          hit: h,
        });
      }
      if (h.drawdown_from_52w_high_pct !== null && h.drawdown_from_52w_high_pct !== undefined && h.drawdown_from_52w_high_pct >= -3) {
        out.push({
          id: `${h.symbol}-52w`,
          symbol: h.symbol,
          exchange: h.exchange,
          tag: "Near 52W High",
          detail: `${h.drawdown_from_52w_high_pct.toFixed(1)}% from 52-week high`,
          tone: "bull",
          icon: TrendingUp,
          hit: h,
        });
      }
      if (h.primary_horizon === "BOTH") {
        out.push({
          id: `${h.symbol}-both`,
          symbol: h.symbol,
          exchange: h.exchange,
          tag: "Swing + Positional BUY",
          detail: `S&P1 score ${h.best_score.toFixed(1)} · R:R 1:${h.risk_reward.toFixed(2)}`,
          tone: "brand",
          icon: Zap,
          hit: h,
        });
      }
    }
    return out.slice(0, 8);
  }, [hits]);

  return (
    <section className="ph-card space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <BellRing className="h-4 w-4 text-brand" />
          <h2 className="text-sm font-extrabold tracking-tight text-ink-primary">
            Detected Market Events
          </h2>
          <span className="rounded-full border border-subtle bg-elevated px-2 py-0.5 font-mono text-[10px] font-bold text-ink-muted">
            EOD{asOfSession ? ` · ${asOfSession}` : ""}
          </span>
        </div>
        <span className="text-[10px] text-ink-muted">
          Based on completed daily bars (not intraday ticks)
        </span>
      </div>

      {events.length === 0 ? (
        <p className="py-4 text-center text-xs text-ink-muted">
          No volume expansions, 52W highs, or dual-horizon BUY triggers detected in the latest scan.
        </p>
      ) : (
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          {events.map((ev) => {
            const Icon = ev.icon;
            const toneCls =
              ev.tone === "bull"
                ? "text-bull bg-emerald-500/15"
                : ev.tone === "warn"
                  ? "text-warn bg-amber-500/15"
                  : "text-brand bg-brand/15";
            return (
              <button
                key={ev.id}
                type="button"
                onClick={() => onSelectSymbol?.(ev.symbol, ev.exchange, ev.hit)}
                className="flex flex-col items-start gap-1.5 rounded-xl border border-subtle bg-elevated/50 p-3 text-left transition hover:border-brand/50 hover:bg-surface"
              >
                <div className="flex w-full items-center justify-between gap-2">
                  <span className="font-mono text-xs font-extrabold text-ink-primary">
                    {ev.symbol}
                  </span>
                  <span className={cn("inline-flex h-6 w-6 items-center justify-center rounded-lg", toneCls)}>
                    <Icon className="h-3.5 w-3.5" />
                  </span>
                </div>
                <span className="text-[11px] font-bold text-ink-secondary">{ev.tag}</span>
                <span className="text-[10px] text-ink-muted">{ev.detail}</span>
              </button>
            );
          })}
        </div>
      )}
    </section>
  );
}
