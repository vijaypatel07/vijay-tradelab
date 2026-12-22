"use client";

import React from "react";
import Link from "next/link";
import { Bell, TrendingUp, Volume2, Zap } from "lucide-react";
import { cn } from "@/lib/cn";
import type { Sp1ScreenerHit } from "@/types/api";

interface LiveUpdatesCardProps {
  isOpen: boolean;
  hits: Sp1ScreenerHit[];
  asOfSession?: string | null;
  onSelectSymbol?: (symbol: string, exchange: "NSE" | "BSE", hit?: Sp1ScreenerHit) => void;
}

export function LiveUpdatesCard({
  isOpen,
  hits,
  asOfSession,
  onSelectSymbol,
}: LiveUpdatesCardProps) {
  const highlights = hits
    .filter((h) => (h.rel_volume ?? 0) >= 1.5 || h.primary_horizon === "BOTH")
    .slice(0, 4);

  return (
    <div className="ph-card flex h-full flex-col justify-between p-4">
      <div className="flex items-center justify-between gap-2 border-b border-subtle pb-2.5">
        <h2 className="text-sm font-extrabold tracking-tight text-ink-primary">
          Live Updates
        </h2>
        <Link
          href="/scanner"
          className="text-[11px] font-bold text-brand hover:underline"
        >
          Configure alerts →
        </Link>
      </div>

      {!isOpen && highlights.length === 0 ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-3 py-8 text-center">
          <div className="text-sm font-extrabold text-ink-primary">Market is closed</div>
          <p className="max-w-[230px] text-[11px] leading-relaxed text-ink-muted">
            Live updates start at 9:15 AM IST on the next trading day. Configure your alerts now to track breakouts &amp; volume surges.
          </p>
          <Link
            href="/scanner"
            className="inline-flex items-center gap-1.5 rounded-lg bg-brand px-4 py-2 text-xs font-bold text-white transition hover:bg-blue-600"
          >
            <Bell className="h-3.5 w-3.5" />
            Configure alerts
          </Link>
        </div>
      ) : (
        <div className="flex-1 divide-y divide-subtle/60 py-1">
          {highlights.length === 0 ? (
            <div className="py-10 text-center text-xs text-ink-muted">
              Scanning for breakouts, 52W highs &amp; volume expansion…
            </div>
          ) : (
            highlights.map((h) => {
              const isVol = (h.rel_volume ?? 0) >= 1.5;
              const isBoth = h.primary_horizon === "BOTH";
              const Icon = isBoth ? Zap : isVol ? Volume2 : TrendingUp;
              return (
                <button
                  key={h.symbol}
                  type="button"
                  onClick={() => onSelectSymbol?.(h.symbol, h.exchange, h)}
                  className="flex w-full items-start gap-2.5 py-2.5 text-left transition hover:bg-elevated/50"
                >
                  <span
                    className={cn(
                      "mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md",
                      isBoth
                        ? "bg-brand/15 text-brand"
                        : "bg-amber-500/15 text-warn"
                    )}
                  >
                    <Icon className="h-3.5 w-3.5" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs font-extrabold text-ink-primary">
                        {h.symbol}
                      </span>
                      <span className="font-mono text-[10px] text-ink-muted">
                        {asOfSession ? `EOD ${asOfSession.slice(5)}` : "EOD"}
                      </span>
                    </div>
                    <div className="truncate text-[11px] text-ink-secondary">
                      {isBoth ? "Swing + Positional BUY" : "Volume expansion"}{" "}
                      {isVol && h.rel_volume ? `(${h.rel_volume.toFixed(2)}×)` : ""}
                    </div>
                  </div>
                </button>
              );
            })
          )}
        </div>
      )}

      <div className="border-t border-subtle pt-2 text-center text-[10px] text-ink-muted">
        New highs, breakouts, volume surges &amp; S&amp;P1 triggers
      </div>
    </div>
  );
}
