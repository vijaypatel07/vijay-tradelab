"use client";

import React, { useMemo, useState } from "react";
import { ArrowRight, GitBranch } from "lucide-react";
import { cn } from "@/lib/cn";
import { formatINR, toNum } from "@/lib/format";
import type { MarketIndexSnapshot, QuoteSnapshot, Sp1ScreenerHit } from "@/types/api";

interface FollowTheMoneyProps {
  indices: MarketIndexSnapshot[];
  movers: QuoteSnapshot[];
  hits: Sp1ScreenerHit[];
  onSelectSymbol?: (symbol: string, exchange: "NSE" | "BSE") => void;
}

interface SectorBucket {
  sector: string;
  avgPct: number;
  stocks: Array<{
    symbol: string;
    exchange: "NSE" | "BSE";
    name: string;
    price: number;
    pct: number;
    score?: number;
  }>;
}

export function FollowTheMoney({
  indices,
  movers,
  hits,
  onSelectSymbol,
}: FollowTheMoneyProps) {
  const sectors = useMemo<SectorBucket[]>(() => {
    const map = new Map<string, SectorBucket["stocks"]>();
    const seen = new Set<string>();

    for (const m of movers) {
      const sec = m.sector?.trim() || "Large Cap";
      const arr = map.get(sec) ?? [];
      const hit = hits.find((h) => h.symbol === m.symbol);
      arr.push({
        symbol: m.symbol,
        exchange: m.exchange,
        name: m.company_name,
        price: toNum(m.last_price),
        pct: toNum(m.change_pct),
        score: hit?.best_score,
      });
      map.set(sec, arr);
      seen.add(m.symbol);
    }

    for (const h of hits) {
      if (seen.has(h.symbol)) continue;
      const sec = h.industry?.trim() || "Other";
      const arr = map.get(sec) ?? [];
      arr.push({
        symbol: h.symbol,
        exchange: h.exchange,
        name: h.company_name,
        price: h.last_price,
        pct: h.return_20d_pct ?? 0,
        score: h.best_score,
      });
      map.set(sec, arr);
    }

    return Array.from(map.entries())
      .map(([sector, stocks]) => ({
        sector,
        avgPct:
          stocks.reduce((acc, s) => acc + s.pct, 0) / Math.max(1, stocks.length),
        stocks: stocks.sort((a, b) => (b.score ?? -1) - (a.score ?? -1) || b.pct - a.pct),
      }))
      .sort((a, b) => b.stocks.length - a.stocks.length || b.avgPct - a.avgPct)
      .slice(0, 8);
  }, [movers, hits]);

  const [selectedSector, setSelectedSector] = useState<string>("");
  const activeSector =
    sectors.find((s) => s.sector === selectedSector) ?? sectors[0] ?? null;

  if (sectors.length === 0) return null;

  return (
    <section className="ph-card space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="ph-kicker flex items-center gap-1.5">
            <GitBranch className="h-3 w-3 text-brand" />
            Market → Sectors → Stocks
          </div>
          <h2 className="mt-0.5 text-lg font-extrabold tracking-tight text-ink-primary">
            Follow the Money
          </h2>
        </div>
        <span className="rounded-full bg-elevated px-2.5 py-0.5 text-[10px] font-bold text-ink-muted">
          Click a sector to inspect stocks
        </span>
      </div>

      <div className="grid gap-3 lg:grid-cols-[0.85fr_1fr_1.35fr]">
        {/* Stage 1: Broad Market */}
        <div className="space-y-2 rounded-xl border border-subtle bg-elevated/40 p-3">
          <div className="text-[10px] font-bold uppercase tracking-wider text-ink-muted">
            1. Broad Market
          </div>
          {indices.slice(0, 4).map((idx) => {
            const pct = toNum(idx.change_pct);
            const up = pct >= 0;
            return (
              <div
                key={idx.symbol}
                className="flex items-center justify-between rounded-lg border border-subtle bg-surface px-2.5 py-2 text-xs"
              >
                <span className="truncate font-bold text-ink-primary">{idx.name}</span>
                <span
                  className={cn(
                    "font-mono font-bold",
                    up ? "text-bull" : "text-bear"
                  )}
                >
                  {up ? "+" : "−"}
                  {Math.abs(pct).toFixed(2)}%
                </span>
              </div>
            );
          })}
        </div>

        {/* Stage 2: Sectors */}
        <div className="space-y-1.5 rounded-xl border border-subtle bg-elevated/40 p-3">
          <div className="flex items-center justify-between text-[10px] font-bold uppercase tracking-wider text-ink-muted">
            <span>2. Sectors</span>
            <ArrowRight className="h-3 w-3" />
          </div>
          <div className="max-h-60 space-y-1.5 overflow-y-auto pr-1">
            {sectors.map((sec) => {
              const active = activeSector?.sector === sec.sector;
              const up = sec.avgPct >= 0;
              return (
                <button
                  key={sec.sector}
                  type="button"
                  onClick={() => setSelectedSector(sec.sector)}
                  className={cn(
                    "flex w-full items-center justify-between rounded-lg border px-2.5 py-2 text-left text-xs transition",
                    active
                      ? "border-brand bg-brand/12 text-ink-primary"
                      : "border-subtle bg-surface text-ink-secondary hover:border-brand/40"
                  )}
                >
                  <span className="min-w-0 truncate font-semibold">
                    {sec.sector}{" "}
                    <span className="font-mono text-[10px] text-ink-muted">
                      ({sec.stocks.length})
                    </span>
                  </span>
                  <span
                    className={cn(
                      "shrink-0 font-mono text-[11px] font-bold",
                      up ? "text-bull" : "text-bear"
                    )}
                  >
                    {up ? "+" : "−"}
                    {Math.abs(sec.avgPct).toFixed(2)}%
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Stage 3: Constituent Stocks */}
        <div className="space-y-1.5 rounded-xl border border-subtle bg-elevated/40 p-3">
          <div className="flex items-center justify-between text-[10px] font-bold uppercase tracking-wider text-ink-muted">
            <span>3. {activeSector?.sector ?? "Stocks"}</span>
            <span>{activeSector?.stocks.length ?? 0} tracked</span>
          </div>
          <div className="grid max-h-60 gap-1.5 overflow-y-auto pr-1 sm:grid-cols-2">
            {(activeSector?.stocks ?? []).slice(0, 10).map((s) => {
              const up = s.pct >= 0;
              return (
                <button
                  key={s.symbol}
                  type="button"
                  onClick={() => onSelectSymbol?.(s.symbol, s.exchange)}
                  className="flex items-center justify-between rounded-lg border border-subtle bg-surface px-2.5 py-2 text-left transition hover:border-brand/50"
                >
                  <div className="min-w-0">
                    <div className="truncate font-mono text-xs font-bold text-ink-primary">
                      {s.symbol}
                    </div>
                    <div className="truncate text-[10px] text-ink-muted">
                      {s.score !== undefined ? `S&P1 ${s.score.toFixed(0)}` : formatINR(s.price)}
                    </div>
                  </div>
                  <span
                    className={cn(
                      "shrink-0 font-mono text-[11px] font-bold",
                      up ? "text-bull" : "text-bear"
                    )}
                  >
                    {up ? "+" : "−"}
                    {Math.abs(s.pct).toFixed(1)}%
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}
