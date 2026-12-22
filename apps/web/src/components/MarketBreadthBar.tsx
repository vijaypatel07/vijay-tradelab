"use client";

import React, { useMemo } from "react";
import Link from "next/link";
import { toNum } from "@/lib/format";
import type { QuoteSnapshot, Sp1ScreenerResponse } from "@/types/api";

interface MarketBreadthBarProps {
  movers: QuoteSnapshot[];
  scan: Sp1ScreenerResponse | null;
}

export function MarketBreadthBar({ movers, scan }: MarketBreadthBarProps) {
  const stats = useMemo(() => {
    const adv = movers.filter((m) => toNum(m.change_pct) > 0).length;
    const dec = movers.filter((m) => toNum(m.change_pct) < 0).length;
    const flat = Math.max(0, movers.length - adv - dec);
    const total = Math.max(1, adv + dec + flat);

    const items = scan?.items ?? [];
    const near52w = items.filter(
      (i) => i.drawdown_from_52w_high_pct !== null && i.drawdown_from_52w_high_pct !== undefined && i.drawdown_from_52w_high_pct >= -5
    ).length;
    const relVolHits = items.filter((i) => (i.rel_volume ?? 0) >= 1.5).length;

    return {
      adv,
      dec,
      flat,
      total: movers.length,
      advPct: (adv / total) * 100,
      flatPct: (flat / total) * 100,
      decPct: (dec / total) * 100,
      advShare: movers.length > 0 ? Math.round((adv / total) * 100) : 0,
      near52w,
      swingBuy: scan?.swing_buy_count ?? 0,
      posBuy: scan?.positional_buy_count ?? 0,
      bothBuy: scan?.both_buy_count ?? 0,
      relVolHits,
    };
  }, [movers, scan]);

  return (
    <section className="space-y-3" aria-label="Market breadth and quick scanner stats">
      <div className="ph-card space-y-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-extrabold tracking-tight text-ink-primary">
            Market breadth
          </h2>
          <span className="font-mono text-[10.5px] text-ink-muted">
            Liquid NSE movers · {stats.total} stocks
          </span>
        </div>

        <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-elevated">
          <div className="bg-emerald-500 transition-all duration-500" style={{ width: `${stats.advPct}%` }} />
          <div className="bg-slate-400/50 transition-all duration-500" style={{ width: `${stats.flatPct}%` }} />
          <div className="bg-rose-500 transition-all duration-500" style={{ width: `${stats.decPct}%` }} />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] font-bold">
          <span className="text-bull">{stats.adv} advancing</span>
          <span className="text-ink-muted">{stats.flat} flat</span>
          <span className="text-bear">{stats.dec} declining</span>
        </div>

        <div className="grid grid-cols-2 gap-3 border-t border-subtle pt-3 sm:grid-cols-4">
          <div>
            <div className="text-[10px] font-bold uppercase tracking-wider text-ink-muted">
              Advancing Share
            </div>
            <div className="mt-1 font-mono text-2xl font-extrabold text-ink-primary">
              {stats.advShare}%
            </div>
          </div>
          <div>
            <div className="text-[10px] font-bold uppercase tracking-wider text-ink-muted">
              Near 52W High
            </div>
            <div className="mt-1 font-mono text-2xl font-extrabold text-ink-primary">
              {stats.near52w}
            </div>
          </div>
          <div>
            <div className="text-[10px] font-bold uppercase tracking-wider text-ink-muted">
              Swing BUY (S&amp;P1)
            </div>
            <div className="mt-1 font-mono text-2xl font-extrabold text-ink-primary">
              {stats.swingBuy}
            </div>
          </div>
          <div>
            <div className="text-[10px] font-bold uppercase tracking-wider text-ink-muted">
              Positional BUY
            </div>
            <div className="mt-1 font-mono text-2xl font-extrabold text-ink-primary">
              {stats.posBuy}
            </div>
          </div>
        </div>
      </div>

      {/* 4-column Quick Scanner Strip */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[
          { label: "S&P1 Swing", count: stats.swingBuy, sub: "2–15 session setups", href: "/sp1" },
          { label: "S&P1 Positional", count: stats.posBuy, sub: "multi-week uptrends", href: "/sp1" },
          { label: "High Rel. Volume", count: stats.relVolHits, sub: "≥ 1.5× 20d avg vol", href: "/sp1" },
          { label: "Both Horizons", count: stats.bothBuy, sub: "dual swing + positional", href: "/sp1" },
        ].map((tile) => (
          <Link
            key={tile.label}
            href={tile.href}
            className="ph-card ph-card-hover p-4"
          >
            <div className="text-[11px] font-semibold text-ink-muted">{tile.label}</div>
            <div className="mt-1 font-mono text-2xl font-extrabold text-ink-primary">
              {tile.count}
            </div>
            <div className="mt-0.5 text-[10.5px] text-ink-muted">{tile.sub}</div>
          </Link>
        ))}
      </div>
    </section>
  );
}
