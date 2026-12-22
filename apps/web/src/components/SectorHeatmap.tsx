"use client";

import React, { useMemo, useState } from "react";
import { LayoutGrid } from "lucide-react";
import { GlidingTabs } from "@/components/GlidingTabs";
import { cn } from "@/lib/cn";
import { toNum } from "@/lib/format";
import type { QuoteSnapshot, Sp1ScreenerHit } from "@/types/api";

interface SectorHeatmapProps {
  hits: Sp1ScreenerHit[];
  movers: QuoteSnapshot[];
  onSelectSymbol?: (symbol: string, exchange: "NSE" | "BSE") => void;
}

type HeatmapMode = "buys" | "movers";

function pctTileClass(pct: number): string {
  if (pct >= 3) return "bg-emerald-600 text-white border-emerald-500/40";
  if (pct >= 1) return "bg-emerald-500/20 text-bull border-emerald-500/35";
  if (pct > 0) return "bg-emerald-500/10 text-bull border-emerald-500/25";
  if (pct <= -3) return "bg-rose-600 text-white border-rose-500/40";
  if (pct <= -1) return "bg-rose-500/20 text-bear border-rose-500/35";
  if (pct < 0) return "bg-rose-500/10 text-bear border-rose-500/25";
  return "bg-elevated text-ink-secondary border-subtle";
}

function scoreTileClass(score: number): string {
  if (score >= 85) return "bg-emerald-600 text-white border-emerald-500/40";
  if (score >= 78) return "bg-emerald-500/25 text-bull border-emerald-500/40";
  return "bg-emerald-500/10 text-bull border-emerald-500/25";
}

export function SectorHeatmap({
  hits,
  movers,
  onSelectSymbol,
}: SectorHeatmapProps) {
  const [mode, setMode] = useState<HeatmapMode>("buys");

  const groupedBuys = useMemo(() => {
    const map = new Map<string, Sp1ScreenerHit[]>();
    for (const h of hits) {
      const sector = h.industry?.trim() || "Other";
      const arr = map.get(sector) ?? [];
      arr.push(h);
      map.set(sector, arr);
    }
    return Array.from(map.entries())
      .sort((a, b) => b[1].length - a[1].length)
      .slice(0, 8);
  }, [hits]);

  const groupedMovers = useMemo(() => {
    const map = new Map<string, QuoteSnapshot[]>();
    for (const m of movers) {
      const sector = m.sector?.trim() || "Large Cap";
      const arr = map.get(sector) ?? [];
      arr.push(m);
      map.set(sector, arr);
    }
    return Array.from(map.entries())
      .sort((a, b) => b[1].length - a[1].length)
      .slice(0, 8);
  }, [movers]);

  return (
    <section className="ph-card space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="ph-kicker flex items-center gap-1.5">
            <LayoutGrid className="h-3 w-3 text-brand" />
            Stock-only heatmap
          </div>
          <h2 className="mt-0.5 text-lg font-extrabold tracking-tight text-ink-primary">
            Sector &amp; Strength Map
          </h2>
        </div>
        <GlidingTabs
          ariaLabel="Heatmap mode"
          value={mode}
          onChange={setMode}
          options={[
            { value: "buys", label: "S&P1 BUY Map", badge: hits.length },
            { value: "movers", label: "Liquid Movers", badge: movers.length },
          ]}
        />
      </div>

      {mode === "buys" ? (
        groupedBuys.length === 0 ? (
          <p className="py-8 text-center text-xs text-ink-muted">
            No BUY signals in the current scan snapshot yet.
          </p>
        ) : (
          <div className="grid gap-3 md:grid-cols-2">
            {groupedBuys.map(([sector, items]) => (
              <div
                key={sector}
                className="rounded-xl border border-subtle bg-elevated/50 p-3"
              >
                <div className="mb-2 flex items-center justify-between gap-2">
                  <span className="truncate text-[11px] font-bold text-ink-primary">
                    {sector}
                  </span>
                  <span className="rounded-full bg-surface px-2 py-0.5 font-mono text-[10px] font-bold text-brand ring-1 ring-subtle">
                    {items.length}
                  </span>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {items
                    .sort((a, b) => b.best_score - a.best_score)
                    .slice(0, 8)
                    .map((item) => (
                      <button
                        key={item.symbol}
                        type="button"
                        onClick={() => onSelectSymbol?.(item.symbol, item.exchange)}
                        className={cn(
                          "rounded-lg border px-2 py-1 text-left transition hover:-translate-y-0.5 hover:shadow-sm",
                          scoreTileClass(item.best_score)
                        )}
                      >
                        <div className="font-mono text-[11px] font-bold leading-none">
                          {item.symbol}
                        </div>
                        <div className="mt-0.5 font-mono text-[9px] opacity-85">
                          {item.best_score.toFixed(0)} · {item.primary_horizon === "BOTH" ? "S+P" : item.primary_horizon === "POSITIONAL" ? "POS" : "SWG"}
                        </div>
                      </button>
                    ))}
                </div>
              </div>
            ))}
          </div>
        )
      ) : groupedMovers.length === 0 ? (
        <p className="py-8 text-center text-xs text-ink-muted">
          No liquid mover quotes available right now.
        </p>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {groupedMovers.map(([sector, items]) => (
            <div
              key={sector}
              className="rounded-xl border border-subtle bg-elevated/50 p-3"
            >
              <div className="mb-2 flex items-center justify-between gap-2">
                <span className="truncate text-[11px] font-bold text-ink-primary">
                  {sector}
                </span>
                <span className="font-mono text-[10px] text-ink-muted">
                  {items.length} stocks
                </span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {items
                  .sort((a, b) => toNum(b.change_pct) - toNum(a.change_pct))
                  .slice(0, 8)
                  .map((m) => {
                    const chg = toNum(m.change_pct);
                    return (
                      <button
                        key={m.symbol}
                        type="button"
                        onClick={() => onSelectSymbol?.(m.symbol, m.exchange)}
                        className={cn(
                          "rounded-lg border px-2 py-1 text-left transition hover:-translate-y-0.5 hover:shadow-sm",
                          pctTileClass(chg)
                        )}
                      >
                        <div className="font-mono text-[11px] font-bold leading-none">
                          {m.symbol}
                        </div>
                        <div className="mt-0.5 font-mono text-[9px] opacity-90">
                          {chg >= 0 ? "+" : "−"}
                          {Math.abs(chg).toFixed(2)}%
                        </div>
                      </button>
                    );
                  })}
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
