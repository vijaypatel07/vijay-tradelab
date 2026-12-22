"use client";

import React, { useMemo } from "react";
import Link from "next/link";
import { cn } from "@/lib/cn";
import { toNum } from "@/lib/format";
import type { QuoteSnapshot, Sp1ScreenerHit } from "@/types/api";

interface SectorsUpDownProps {
  movers: QuoteSnapshot[];
  hits: Sp1ScreenerHit[];
}

interface SectorStat {
  sector: string;
  avgPct: number;
  up: number;
  down: number;
}

export function SectorsUpDown({ movers, hits }: SectorsUpDownProps) {
  const { upSectors, downSectors, maxAbs } = useMemo(() => {
    const map = new Map<string, { sum: number; count: number; up: number; down: number }>();
    const seen = new Set<string>();

    for (const m of movers) {
      const hit = hits.find((h) => h.symbol === m.symbol);
      const sec = m.sector?.trim() || hit?.industry?.trim() || "Large Cap";
      const pct = toNum(m.change_pct);
      const cur = map.get(sec) ?? { sum: 0, count: 0, up: 0, down: 0 };
      cur.sum += pct;
      cur.count += 1;
      if (pct >= 0) cur.up += 1;
      else cur.down += 1;
      map.set(sec, cur);
      seen.add(m.symbol);
    }

    const list: SectorStat[] = Array.from(map.entries()).map(([sector, d]) => ({
      sector,
      avgPct: d.count > 0 ? d.sum / d.count : 0,
      up: d.up,
      down: d.down,
    }));

    const up = list.filter((s) => s.avgPct >= 0).sort((a, b) => b.avgPct - a.avgPct).slice(0, 6);
    const down = list.filter((s) => s.avgPct < 0).sort((a, b) => a.avgPct - b.avgPct).slice(0, 6);
    const mx = Math.max(0.5, ...list.map((s) => Math.abs(s.avgPct)));

    return { upSectors: up, downSectors: down, maxAbs: mx };
  }, [movers, hits]);

  const renderCard = (title: string, items: SectorStat[], isUp: boolean) => (
    <div className="ph-card flex h-full flex-col justify-between p-4">
      <div>
        <div className="mb-3 flex items-center justify-between gap-2">
          <h2 className="text-sm font-extrabold tracking-tight text-ink-primary">
            {title}
          </h2>
          <Link href="/treemap" className="text-[11px] font-bold text-brand hover:underline">
            View all →
          </Link>
        </div>

        {items.length === 0 ? (
          <div className="py-10 text-center text-xs text-ink-muted">
            {isUp ? "No sectors advancing in this snapshot." : "No sectors declining in this snapshot."}
          </div>
        ) : (
          <div className="space-y-2.5">
            {items.map((sec) => {
              const w = Math.max(8, Math.min(100, (Math.abs(sec.avgPct) / maxAbs) * 100));
              return (
                <div
                  key={sec.sector}
                  className="grid grid-cols-[minmax(0,1.1fr)_1fr_auto_auto] items-center gap-2 text-xs"
                >
                  <span className="truncate font-semibold text-ink-primary">
                    {sec.sector}
                  </span>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-elevated">
                    <div
                      className={cn(
                        "h-full rounded-full",
                        isUp ? "bg-emerald-500" : "bg-rose-500"
                      )}
                      style={{ width: `${w}%` }}
                    />
                  </div>
                  <span
                    className={cn(
                      "w-12 text-right font-mono text-[11px] font-bold",
                      isUp ? "text-bull" : "text-bear"
                    )}
                  >
                    {isUp ? "+" : "−"}
                    {Math.abs(sec.avgPct).toFixed(2)}%
                  </span>
                  <span className="w-12 text-right font-mono text-[10px] text-ink-muted">
                    {sec.up}↑ {sec.down}↓
                  </span>
                </div>
              );
            })}
          </div>
        )}
      </div>

      <p className="mt-3 border-t border-subtle/60 pt-2 text-[10px] text-ink-muted">
        Average move of tracked liquid NSE stocks in each sector
      </p>
    </div>
  );

  return (
    <>
      {renderCard("Sectors up", upSectors, true)}
      {renderCard("Sectors down", downSectors, false)}
    </>
  );
}
