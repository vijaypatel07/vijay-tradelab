"use client";

import React, { useMemo } from "react";
import { ArrowDownRight, ArrowUpRight, Flame, Waves } from "lucide-react";
import { cn } from "@/lib/cn";
import { formatINR, toNum } from "@/lib/format";
import type { QuoteSnapshot, Sp1ScreenerHit } from "@/types/api";

interface MoneyFlowAndMoversProps {
  movers: QuoteSnapshot[];
  hits: Sp1ScreenerHit[];
  onSelectSymbol?: (symbol: string, exchange: "NSE" | "BSE") => void;
}

interface SectorFlow {
  sector: string;
  avgPct: number;
  count: number;
  buyCount: number;
}

export function MoneyFlowAndMovers({
  movers,
  hits,
  onSelectSymbol,
}: MoneyFlowAndMoversProps) {
  const sectorFlows = useMemo<SectorFlow[]>(() => {
    const map = new Map<string, { sumPct: number; count: number; buyCount: number }>();
    for (const m of movers) {
      const sec = m.sector?.trim() || "Large Cap";
      const cur = map.get(sec) ?? { sumPct: 0, count: 0, buyCount: 0 };
      cur.sumPct += toNum(m.change_pct);
      cur.count += 1;
      map.set(sec, cur);
    }
    for (const h of hits) {
      const sec = h.industry?.trim() || "Other";
      const cur = map.get(sec) ?? { sumPct: 0, count: 0, buyCount: 0 };
      cur.buyCount += 1;
      if (h.return_20d_pct !== null && h.return_20d_pct !== undefined && cur.count === 0) {
        cur.sumPct += h.return_20d_pct / 20;
      }
      map.set(sec, cur);
    }
    return Array.from(map.entries())
      .map(([sector, d]) => ({
        sector,
        avgPct: d.count > 0 ? d.sumPct / d.count : d.sumPct,
        count: d.count,
        buyCount: d.buyCount,
      }))
      .sort((a, b) => b.avgPct - a.avgPct);
  }, [movers, hits]);

  const fastestMovers = useMemo(() => {
    return [...movers]
      .sort((a, b) => Math.abs(toNum(b.change_pct)) - Math.abs(toNum(a.change_pct)))
      .slice(0, 10);
  }, [movers]);

  if (sectorFlows.length === 0 && fastestMovers.length === 0) return null;

  const flowLoop = [...sectorFlows, ...sectorFlows];
  const moverLoop = [...fastestMovers, ...fastestMovers];

  return (
    <section className="space-y-3" aria-label="Money Flow and Fastest Movers">
      {/* Money Flow Strip */}
      {sectorFlows.length > 0 && (
        <div className="ph-card space-y-2.5 overflow-hidden py-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Waves className="h-4 w-4 text-brand" />
              <h2 className="text-sm font-extrabold tracking-tight text-ink-primary">
                Money Flow by Sector
              </h2>
              <span className="rounded-full bg-elevated px-2 py-0.5 text-[10px] font-bold text-ink-muted">
                DELAYED · Hover to pause
              </span>
            </div>
            <span className="text-[10px] text-ink-muted">
              Derived from liquid movers &amp; S&amp;P1 BUY counts
            </span>
          </div>
          <div className="vtl-marquee-wrap overflow-hidden">
            <div className="vtl-marquee-track py-1" style={{ animationDuration: "44s" }}>
              {flowLoop.map((f, idx) => {
                const strong = f.avgPct >= 0;
                return (
                  <div
                    key={`${f.sector}-${idx}`}
                    className={cn(
                      "mx-1.5 inline-flex shrink-0 items-center gap-2.5 rounded-xl border px-3 py-2 text-xs",
                      strong
                        ? "border-emerald-500/30 bg-emerald-500/10"
                        : "border-rose-500/30 bg-rose-500/10"
                    )}
                  >
                    {strong ? (
                      <ArrowUpRight className="h-3.5 w-3.5 text-bull" />
                    ) : (
                      <ArrowDownRight className="h-3.5 w-3.5 text-bear" />
                    )}
                    <span className="font-bold text-ink-primary">{f.sector}</span>
                    <span
                      className={cn(
                        "font-mono font-extrabold",
                        strong ? "text-bull" : "text-bear"
                      )}
                    >
                      {strong ? "+" : "−"}
                      {Math.abs(f.avgPct).toFixed(2)}%
                    </span>
                    {f.buyCount > 0 && (
                      <span className="rounded-full bg-surface px-1.5 py-0.5 font-mono text-[9px] font-bold text-brand ring-1 ring-subtle">
                        {f.buyCount} BUY
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {/* Fastest Movers Strip */}
      {fastestMovers.length > 0 && (
        <div className="ph-card space-y-2.5 overflow-hidden py-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Flame className="h-4 w-4 text-warn" />
              <h2 className="text-sm font-extrabold tracking-tight text-ink-primary">
                Fastest Movers
              </h2>
              <span className="rounded-full bg-elevated px-2 py-0.5 text-[10px] font-bold text-ink-muted">
                DELAYED · Hover to pause
              </span>
            </div>
            <span className="text-[10px] text-ink-muted">
              Click any stock to open quick trade plan
            </span>
          </div>
          <div className="vtl-marquee-wrap overflow-hidden">
            <div className="vtl-marquee-track py-1" style={{ animationDuration: "36s" }}>
              {moverLoop.map((m, idx) => {
                const pct = toNum(m.change_pct);
                const up = pct >= 0;
                return (
                  <button
                    key={`${m.symbol}-${idx}`}
                    type="button"
                    onClick={() => onSelectSymbol?.(m.symbol, m.exchange)}
                    className="mx-1.5 inline-flex shrink-0 items-center gap-2 rounded-xl border border-subtle bg-elevated/70 px-3 py-1.5 text-left transition hover:border-brand/50 hover:bg-surface"
                  >
                    <span className="font-mono text-xs font-extrabold text-ink-primary">
                      {m.symbol}
                    </span>
                    <span className="font-mono text-[11px] text-ink-secondary">
                      {formatINR(m.last_price)}
                    </span>
                    <span
                      className={cn(
                        "rounded-full px-1.5 py-0.5 font-mono text-[10px] font-bold",
                        up ? "bg-emerald-500/15 text-bull" : "bg-rose-500/15 text-bear"
                      )}
                    >
                      {up ? "+" : "−"}
                      {Math.abs(pct).toFixed(2)}%
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
