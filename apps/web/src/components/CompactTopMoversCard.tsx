"use client";

import React from "react";
import Link from "next/link";
import { MiniSparkline } from "@/components/MiniSparkline";
import { toNum } from "@/lib/format";
import type { QuoteSnapshot } from "@/types/api";

interface CompactTopMoversCardProps {
  gainers: QuoteSnapshot[];
  losers: QuoteSnapshot[];
  loading?: boolean;
  onSelectSymbol?: (symbol: string, exchange: "NSE" | "BSE") => void;
}

export function CompactTopMoversCard({
  gainers,
  losers,
  loading = false,
  onSelectSymbol,
}: CompactTopMoversCardProps) {
  return (
    <div className="ph-card flex h-full flex-col justify-between p-4">
      <div>
        <div className="mb-3 flex items-center justify-between gap-2">
          <h2 className="text-sm font-extrabold tracking-tight text-ink-primary">
            Top Gainers &amp; Losers
          </h2>
          <Link href="/markets" className="text-[11px] font-bold text-brand hover:underline">
            View all →
          </Link>
        </div>

        <div className="grid grid-cols-2 gap-3">
          {/* Gainers column */}
          <div className="space-y-1.5">
            <div className="text-[9.5px] font-bold uppercase tracking-wider text-bull">
              Top Gainers
            </div>
            {loading && gainers.length === 0 ? (
              <div className="py-6 text-[11px] text-ink-muted">Loading…</div>
            ) : gainers.length === 0 ? (
              <div className="py-6 text-[11px] text-ink-muted">None in snapshot</div>
            ) : (
              gainers.slice(0, 5).map((m) => {
                const pct = toNum(m.change_pct);
                return (
                  <button
                    key={m.symbol}
                    type="button"
                    onClick={() => onSelectSymbol?.(m.symbol, m.exchange)}
                    className="flex w-full items-center justify-between gap-1.5 rounded-lg py-1 text-left transition hover:bg-elevated/60"
                  >
                    <div className="min-w-0">
                      <div className="truncate font-mono text-[10.5px] font-extrabold text-ink-primary">
                        {m.symbol}
                      </div>
                      <div className="truncate text-[9px] text-ink-muted">
                        {m.company_name}
                      </div>
                    </div>
                    <MiniSparkline changePct={pct} seed={m.symbol} width={34} height={16} />
                    <span className="shrink-0 font-mono text-[10px] font-bold text-bull">
                      +{Math.abs(pct).toFixed(2)}%
                    </span>
                  </button>
                );
              })
            )}
          </div>

          {/* Losers column */}
          <div className="space-y-1.5">
            <div className="text-[9.5px] font-bold uppercase tracking-wider text-bear">
              Top Losers
            </div>
            {loading && losers.length === 0 ? (
              <div className="py-6 text-[11px] text-ink-muted">Loading…</div>
            ) : losers.length === 0 ? (
              <div className="py-6 text-[11px] text-ink-muted">None in snapshot</div>
            ) : (
              losers.slice(0, 5).map((m) => {
                const pct = toNum(m.change_pct);
                return (
                  <button
                    key={m.symbol}
                    type="button"
                    onClick={() => onSelectSymbol?.(m.symbol, m.exchange)}
                    className="flex w-full items-center justify-between gap-1.5 rounded-lg py-1 text-left transition hover:bg-elevated/60"
                  >
                    <div className="min-w-0">
                      <div className="truncate font-mono text-[10.5px] font-extrabold text-ink-primary">
                        {m.symbol}
                      </div>
                      <div className="truncate text-[9px] text-ink-muted">
                        {m.company_name}
                      </div>
                    </div>
                    <MiniSparkline changePct={pct} seed={m.symbol} width={34} height={16} />
                    <span className="shrink-0 font-mono text-[10px] font-bold text-bear">
                      −{Math.abs(pct).toFixed(2)}%
                    </span>
                  </button>
                );
              })
            )}
          </div>
        </div>
      </div>

      <p className="mt-3 border-t border-subtle/60 pt-2 text-center text-[10px] text-ink-muted">
        Liquid NSE stocks · delayed session change
      </p>
    </div>
  );
}
