"use client";

import React, { useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  Loader2,
  Pause,
  Play,
  RefreshCw,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { cn } from "@/lib/cn";
import { formatINR, toNum } from "@/lib/format";
import type { QuoteSnapshot, Sp1ScreenerHit } from "@/types/api";

interface MoneyFlowAndMoversProps {
  movers: QuoteSnapshot[];
  hits: Sp1ScreenerHit[];
  asOfSession?: string | null;
  loading?: boolean;
  onRetry?: () => void;
  onSelectSymbol?: (symbol: string, exchange: "NSE" | "BSE", hit?: Sp1ScreenerHit) => void;
}

interface FlowStock {
  symbol: string;
  name: string;
  sector: string;
  exchange: "NSE" | "BSE";
  price: number;
  changePct: number;
  turnoverCr: number;
  relVol: number;
  hit?: Sp1ScreenerHit;
}

interface SectorSummary {
  sector: string;
  avgPct: number;
  inflowCr: number;
  outflowCr: number;
  totalCr: number;
}

function fmtCr(v: number): string {
  if (!Number.isFinite(v) || v <= 0) return "₹0 cr";
  if (v >= 100) return `₹${Math.round(v).toLocaleString("en-IN")} cr`;
  return `₹${v.toFixed(1)} cr`;
}

function calcTurnoverCr(m?: QuoteSnapshot, h?: Sp1ScreenerHit): number {
  if (h?.avg_turnover_20d_cr && h.avg_turnover_20d_cr > 0) {
    return Number(h.avg_turnover_20d_cr);
  }
  if (m && toNum(m.last_price) > 0 && (m.volume ?? 0) > 0) {
    return (toNum(m.last_price) * Number(m.volume)) / 1e7;
  }
  return 0;
}

function shortStockName(name: string, symbol: string): string {
  const cleaned = name
    .replace(/\s+(Limited|Ltd\.?|India\s+Limited|Corp\.?)$/i, "")
    .trim();
  if (cleaned.length <= 18) return cleaned || symbol;
  return symbol;
}

// Organic floating bubble layouts matching the benchmark radial cluster
const INFLOW_SLOTS: Array<{
  x: number;
  y: number;
  size: number;
  bob: number;
  dur: number;
  delay: number;
  doubleHalo?: boolean;
}> = [
  { x: 76, y: 41, size: 100, bob: -6, dur: 4.5, delay: 0, doubleHalo: true },
  { x: 52, y: 50, size: 78, bob: -5, dur: 4.0, delay: 0.45 },
  { x: 40, y: 20, size: 68, bob: -7, dur: 4.8, delay: 0.85 },
  { x: 18, y: 44, size: 70, bob: -5, dur: 4.2, delay: 1.1 },
  { x: 34, y: 69, size: 74, bob: -6, dur: 5.0, delay: 0.65 },
  { x: 64, y: 78, size: 66, bob: -5, dur: 4.4, delay: 1.4 },
];

const OUTFLOW_SLOTS: Array<{
  x: number;
  y: number;
  size: number;
  bob: number;
  dur: number;
  delay: number;
  doubleHalo?: boolean;
}> = [
  { x: 46, y: 48, size: 86, bob: -6, dur: 4.4, delay: 0.15, doubleHalo: true },
  { x: 74, y: 38, size: 78, bob: -5, dur: 4.1, delay: 0.6 },
  { x: 24, y: 46, size: 76, bob: -7, dur: 4.9, delay: 0.9 },
  { x: 36, y: 17, size: 64, bob: -5, dur: 4.0, delay: 1.25 },
  { x: 64, y: 70, size: 66, bob: -6, dur: 4.7, delay: 0.5 },
  { x: 24, y: 79, size: 64, bob: -5, dur: 4.3, delay: 1.55 },
];

const AMBIENT_DOTS: Array<{ x: number; y: number; r: number }> = [
  { x: 12, y: 16, r: 2.5 },
  { x: 89, y: 18, r: 2 },
  { x: 92, y: 62, r: 2.5 },
  { x: 10, y: 74, r: 2 },
  { x: 62, y: 12, r: 1.8 },
];

export function MoneyFlowAndMovers({
  movers,
  hits,
  asOfSession,
  loading = false,
  onRetry,
  onSelectSymbol,
}: MoneyFlowAndMoversProps) {
  const [paused, setPaused] = useState(false);
  const [hoverCardsOn, setHoverCardsOn] = useState(true);
  const [howToOpen, setHowToOpen] = useState(false);
  const [hoveredFlowStock, setHoveredFlowStock] = useState<FlowStock | null>(null);
  const [hoveredBubbleStock, setHoveredBubbleStock] = useState<FlowStock | null>(null);
  const [hoveredSector, setHoveredSector] = useState<string | null>(null);

  const { sectors, inflows, outflows, inflowTotal, outflowTotal, maxSectorCr } = useMemo(() => {
    const stockMap = new Map<string, FlowStock>();

    for (const m of movers) {
      const hit = hits.find((h) => h.symbol === m.symbol);
      const turnoverCr = calcTurnoverCr(m, hit);
      stockMap.set(m.symbol, {
        symbol: m.symbol,
        name: m.company_name || m.symbol,
        sector: m.sector?.trim() || hit?.industry?.trim() || "Large Cap",
        exchange: m.exchange,
        price: toNum(m.last_price),
        changePct: toNum(m.change_pct),
        turnoverCr: turnoverCr || 1,
        relVol: hit?.rel_volume ?? 1,
        hit,
      });
    }

    for (const h of hits) {
      if (stockMap.has(h.symbol)) continue;
      stockMap.set(h.symbol, {
        symbol: h.symbol,
        name: h.company_name || h.symbol,
        sector: h.industry?.trim() || "Other",
        exchange: h.exchange,
        price: h.last_price,
        changePct: h.return_20d_pct ? h.return_20d_pct / 20 : 0.4,
        turnoverCr: h.avg_turnover_20d_cr ?? 1,
        relVol: h.rel_volume ?? 1,
        hit: h,
      });
    }

    const all = Array.from(stockMap.values());
    const sectorAgg = new Map<
      string,
      { sumPct: number; count: number; inflowCr: number; outflowCr: number }
    >();

    for (const s of all) {
      const cur = sectorAgg.get(s.sector) ?? {
        sumPct: 0,
        count: 0,
        inflowCr: 0,
        outflowCr: 0,
      };
      cur.sumPct += s.changePct;
      cur.count += 1;
      if (s.changePct >= 0) cur.inflowCr += s.turnoverCr;
      else cur.outflowCr += s.turnoverCr;
      sectorAgg.set(s.sector, cur);
    }

    const sectorList: SectorSummary[] = Array.from(sectorAgg.entries())
      .map(([sector, d]) => ({
        sector,
        avgPct: d.count > 0 ? d.sumPct / d.count : 0,
        inflowCr: d.inflowCr,
        outflowCr: d.outflowCr,
        totalCr: d.inflowCr + d.outflowCr,
      }))
      .sort((a, b) => b.totalCr - a.totalCr)
      .slice(0, 15);

    const inflowList = all
      .filter((s) => s.changePct >= 0)
      .sort((a, b) => b.turnoverCr - a.turnoverCr || b.changePct - a.changePct)
      .slice(0, 8);

    const outflowList = all
      .filter((s) => s.changePct < 0)
      .sort((a, b) => b.turnoverCr - a.turnoverCr || a.changePct - b.changePct)
      .slice(0, 8);

    return {
      sectors: sectorList,
      inflows: inflowList,
      outflows: outflowList,
      inflowTotal: inflowList.reduce((acc, s) => acc + s.turnoverCr, 0),
      outflowTotal: outflowList.reduce((acc, s) => acc + s.turnoverCr, 0),
      maxSectorCr: Math.max(1, ...sectorList.map((s) => Math.max(s.inflowCr, s.outflowCr))),
    };
  }, [movers, hits]);

  const focusSector = hoveredSector ?? hoveredFlowStock?.sector ?? null;

  if (sectors.length === 0 && inflows.length === 0 && outflows.length === 0) {
    return (
      <section
        className="grid gap-4 xl:grid-cols-[1.5fr_0.9fr]"
        aria-label="Animated Money Flow and Fastest Movers"
      >
        <div className="ph-card p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xl font-extrabold tracking-tight text-ink-primary">
              Money{" "}
              <span className="font-serif text-[1.55rem] font-normal italic text-brand">
                flow
              </span>
            </h2>
          </div>
          <div className="mt-5 flex min-h-[220px] flex-col items-center justify-center gap-2.5 rounded-2xl border border-subtle bg-elevated/40 p-6 text-center text-xs text-ink-muted">
            {loading ? (
              <>
                <Loader2 className="h-5 w-5 animate-spin text-brand" />
                <span>Loading NSE sector &amp; stock flow animation…</span>
              </>
            ) : (
              <>
                <span>Stock mover data is temporarily unavailable.</span>
                {onRetry && (
                  <button
                    type="button"
                    onClick={onRetry}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-brand px-3 py-1.5 text-xs font-bold text-white hover:bg-blue-600"
                  >
                    <RefreshCw className="h-3.5 w-3.5" /> Retry load
                  </button>
                )}
              </>
            )}
          </div>
        </div>
        <div className="ph-card p-5">
          <h2 className="text-xl font-extrabold tracking-tight text-ink-primary">
            Fastest{" "}
            <span className="font-serif text-[1.55rem] font-normal italic text-brand">
              movers
            </span>
          </h2>
          <div className="mt-5 flex min-h-[220px] flex-col items-center justify-center gap-2 rounded-2xl border border-subtle bg-elevated/40 p-6 text-center text-xs text-ink-muted">
            {loading ? (
              <>
                <Loader2 className="h-5 w-5 animate-spin text-brand" />
                <span>Loading inflow &amp; outflow bubble clusters…</span>
              </>
            ) : (
              <span>Waiting for NSE delayed mover quotes.</span>
            )}
          </div>
        </div>
      </section>
    );
  }

  const fastestIn = inflows[0];
  const fastestOut = outflows[0];

  // Calculate spine heights cleanly based on inflow vs outflow presence
  const hasIn = inflows.length > 0;
  const hasOut = outflows.length > 0;
  const greenSpineTop = 18;
  const greenSpineHeight = hasOut ? 205 : 365;
  const redSpineTop = hasIn ? 237 : 18;
  const redSpineHeight = hasIn ? 205 : 365;

  return (
    <section
      className={cn(
        "grid items-stretch gap-4 xl:grid-cols-[1.55fr_0.9fr]",
        paused && "vtl-motion-paused"
      )}
      aria-label="Animated Money Flow and Fastest Movers"
    >
      {/* ==================== LEFT: MONEY FLOW ==================== */}
      <div className="ph-card relative flex h-full flex-col justify-between overflow-hidden p-5">
        {/* Clean benchmark header bar */}
        <div className="flex flex-wrap items-center justify-between gap-2.5 border-b border-subtle/60 pb-3">
          <p className="text-[11px] font-medium text-ink-muted">
            More lines = more ₹ · Dot speed = volume vs normal · Glow = surge
            {asOfSession ? (
              <span className="ml-2 font-mono text-[10px] text-ink-secondary">
                · {asOfSession}
              </span>
            ) : null}
          </p>
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setPaused((p) => !p)}
              className="inline-flex items-center gap-1.5 rounded-full border border-subtle bg-elevated px-3 py-1 text-[11px] font-semibold text-ink-primary transition hover:border-brand/50"
            >
              {paused ? (
                <Play className="h-3 w-3 text-bull" />
              ) : (
                <Pause className="h-3 w-3 text-brand" />
              )}
              {paused ? "Play motion" : "Pause motion"}
            </button>
            <button
              type="button"
              onClick={() => {
                setHoverCardsOn((h) => !h);
                setHoveredFlowStock(null);
                setHoveredBubbleStock(null);
                setHoveredSector(null);
              }}
              className={cn(
                "rounded-full border px-3 py-1 text-[11px] font-semibold transition",
                hoverCardsOn
                  ? "border-brand/40 bg-brand/10 text-brand"
                  : "border-subtle bg-elevated text-ink-muted"
              )}
            >
              Hover cards: {hoverCardsOn ? "On" : "Off"}
            </button>
          </div>
        </div>

        {/* 3-Column Animated Flow Canvas */}
        <div className="mt-4 grid flex-1 items-stretch gap-1 md:grid-cols-[0.95fr_165px_1.15fr]">
          {/* Left column: Sectors + dual green/red micro-bars */}
          <div className="flex flex-col justify-between gap-1 py-1">
            {sectors.map((sec) => {
              const greenW =
                sec.inflowCr > 0
                  ? Math.max(6, Math.min(100, (sec.inflowCr / maxSectorCr) * 100))
                  : 0;
              const redW =
                sec.outflowCr > 0
                  ? Math.max(6, Math.min(100, (sec.outflowCr / maxSectorCr) * 100))
                  : 0;
              const up = sec.avgPct >= 0;
              const dimmed = focusSector !== null && focusSector !== sec.sector;
              return (
                <button
                  key={sec.sector}
                  type="button"
                  onMouseEnter={() => hoverCardsOn && setHoveredSector(sec.sector)}
                  onMouseLeave={() => setHoveredSector(null)}
                  className={cn(
                    "grid grid-cols-[minmax(0,1fr)_48px_46px] items-center gap-1.5 rounded-md px-1 py-0.5 text-left transition-opacity",
                    dimmed ? "opacity-20" : "opacity-100"
                  )}
                >
                  <div className="min-w-0 leading-tight">
                    <div className="truncate text-[11px] font-bold text-ink-primary">
                      {sec.sector}
                    </div>
                    <div
                      className={cn(
                        "font-mono text-[9.5px] font-semibold",
                        up ? "text-bull" : "text-bear"
                      )}
                    >
                      {up ? "+" : "−"}
                      {Math.abs(sec.avgPct).toFixed(2)}%
                    </div>
                  </div>
                  <div className="space-y-1">
                    <div className="h-[5px] w-full overflow-hidden rounded-full bg-elevated/80">
                      <div
                        className="h-full rounded-full bg-[#10b981] shadow-[0_0_6px_rgba(16,185,129,0.55)]"
                        style={{ width: `${greenW}%` }}
                      />
                    </div>
                    <div className="h-[5px] w-full overflow-hidden rounded-full bg-elevated/80">
                      <div
                        className="h-full rounded-full bg-[#f43f5e] shadow-[0_0_6px_rgba(244,63,94,0.55)]"
                        style={{ width: `${redW}%` }}
                      />
                    </div>
                  </div>
                  <div className="text-right font-mono text-[9px] leading-tight">
                    <div className="text-emerald-400/90">{fmtCr(sec.inflowCr)}</div>
                    <div className="text-rose-400/90">{fmtCr(sec.outflowCr)}</div>
                  </div>
                </button>
              );
            })}
          </div>

          {/* Center SVG: Spine + Curved S-curve dotted flow lines */}
          <div className="relative hidden md:block">
            <svg
              viewBox="0 0 165 460"
              preserveAspectRatio="none"
              className="h-full w-full"
              aria-hidden="true"
            >
              {/* Soft subtle glow behind vertical spines */}
              {hasIn && (
                <rect
                  x="11"
                  y={greenSpineTop}
                  width="14"
                  height={greenSpineHeight}
                  rx="7"
                  fill="rgba(16,185,129,0.16)"
                />
              )}
              {hasOut && (
                <rect
                  x="11"
                  y={redSpineTop}
                  width="14"
                  height={redSpineHeight}
                  rx="7"
                  fill="rgba(244,63,94,0.16)"
                />
              )}

              {/* Primary rounded vertical spine capsules */}
              {hasIn && (
                <rect
                  x="14"
                  y={greenSpineTop}
                  width="8"
                  height={greenSpineHeight}
                  rx="4"
                  fill="#10d47e"
                  className="vtl-flow-spine"
                />
              )}
              {hasOut && (
                <rect
                  x="14"
                  y={redSpineTop}
                  width="8"
                  height={redSpineHeight}
                  rx="4"
                  fill="#f43f5e"
                  className="vtl-flow-spine"
                />
              )}

              {/* S-curve dotted flow lines from GREEN spine -> 8 INFLOW stocks */}
              {inflows.map((s, i) => {
                const startY =
                  greenSpineTop +
                  20 +
                  ((i + 0.5) / Math.max(1, inflows.length)) * (greenSpineHeight - 40);
                const endY =
                  42 + ((i + 0.5) / Math.max(1, inflows.length)) * (hasOut ? 172 : 365);
                const dimmed = focusSector !== null && focusSector !== s.sector;
                const dur = Math.max(0.65, Math.min(2.2, 1.45 / Math.max(0.5, s.relVol)));
                const d = `M 22 ${startY} C 76 ${startY}, 98 ${endY}, 162 ${endY}`;
                return (
                  <g
                    key={`cin-${s.symbol}`}
                    style={{ opacity: dimmed ? 0.08 : 0.92, transition: "opacity 180ms ease" }}
                  >
                    <path d={d} fill="none" stroke="rgba(16,185,129,0.28)" strokeWidth="1.2" />
                    <path
                      d={d}
                      fill="none"
                      stroke="#34d399"
                      strokeWidth="2.1"
                      className="vtl-flow-dotline"
                      style={{ ["--flow-dur" as string]: `${dur}s` }}
                    />
                  </g>
                );
              })}

              {/* S-curve dotted flow lines from RED spine -> 8 OUTFLOW stocks */}
              {outflows.map((s, i) => {
                const startY =
                  redSpineTop +
                  20 +
                  ((i + 0.5) / Math.max(1, outflows.length)) * (redSpineHeight - 40);
                const endY =
                  (hasIn ? 260 : 42) +
                  ((i + 0.5) / Math.max(1, outflows.length)) * (hasIn ? 182 : 365);
                const dimmed = focusSector !== null && focusSector !== s.sector;
                const dur = Math.max(0.65, Math.min(2.2, 1.45 / Math.max(0.5, s.relVol)));
                const d = `M 22 ${startY} C 76 ${startY}, 98 ${endY}, 162 ${endY}`;
                return (
                  <g
                    key={`cout-${s.symbol}`}
                    style={{ opacity: dimmed ? 0.08 : 0.92, transition: "opacity 180ms ease" }}
                  >
                    <path d={d} fill="none" stroke="rgba(244,63,94,0.28)" strokeWidth="1.2" />
                    <path
                      d={d}
                      fill="none"
                      stroke="#fb7185"
                      strokeWidth="2.1"
                      className="vtl-flow-dotline"
                      style={{ ["--flow-dur" as string]: `${dur}s` }}
                    />
                  </g>
                );
              })}
            </svg>
          </div>

          {/* Right column: Top INFLOW & OUTFLOW stocks */}
          <div className="flex flex-col justify-between gap-4 py-1 pl-1">
            {hasIn && (
              <div className="flex flex-col">
                <div className="mb-1.5 flex items-baseline justify-between gap-2 pb-1">
                  <span className="inline-flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-ink-muted">
                    <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 vtl-pulse" />
                    Inflow est.
                  </span>
                  <span className="font-mono text-lg font-extrabold tracking-tight text-bull">
                    {fmtCr(inflowTotal)}
                  </span>
                </div>
                <div className="space-y-0.5">
                  {inflows.map((s) => {
                    const dimmed = focusSector !== null && focusSector !== s.sector;
                    return (
                      <button
                        key={`in-${s.symbol}`}
                        type="button"
                        onMouseEnter={() => hoverCardsOn && setHoveredFlowStock(s)}
                        onMouseLeave={() => setHoveredFlowStock(null)}
                        onClick={() => onSelectSymbol?.(s.symbol, s.exchange, s.hit)}
                        className={cn(
                          "group flex w-full items-center justify-between gap-2 rounded-md px-1.5 py-[3px] text-left transition hover:bg-emerald-500/10",
                          dimmed ? "opacity-20" : "opacity-100"
                        )}
                      >
                        <span className="flex min-w-0 items-center gap-2">
                          <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400" />
                          <span className="truncate text-[12px] font-bold text-ink-primary group-hover:text-bull">
                            {shortStockName(s.name, s.symbol)}
                          </span>
                        </span>
                        <span className="shrink-0 font-mono text-[11.5px] font-bold text-bull">
                          {fmtCr(s.turnoverCr)}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {hasOut && (
              <div className="flex flex-col">
                <div className="mb-1.5 flex items-baseline justify-between gap-2 pb-1">
                  <span className="inline-flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-ink-muted">
                    <span className="h-1.5 w-1.5 rounded-full bg-rose-400" />
                    Outflow est.
                  </span>
                  <span className="font-mono text-lg font-extrabold tracking-tight text-bear">
                    {fmtCr(outflowTotal)}
                  </span>
                </div>
                <div className="space-y-0.5">
                  {outflows.map((s) => {
                    const dimmed = focusSector !== null && focusSector !== s.sector;
                    return (
                      <button
                        key={`out-${s.symbol}`}
                        type="button"
                        onMouseEnter={() => hoverCardsOn && setHoveredFlowStock(s)}
                        onMouseLeave={() => setHoveredFlowStock(null)}
                        onClick={() => onSelectSymbol?.(s.symbol, s.exchange, s.hit)}
                        className={cn(
                          "group flex w-full items-center justify-between gap-2 rounded-md px-1.5 py-[3px] text-left transition hover:bg-rose-500/10",
                          dimmed ? "opacity-20" : "opacity-100"
                        )}
                      >
                        <span className="flex min-w-0 items-center gap-2">
                          <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-rose-400" />
                          <span className="truncate text-[12px] font-bold text-ink-primary group-hover:text-bear">
                            {shortStockName(s.name, s.symbol)}
                          </span>
                        </span>
                        <span className="shrink-0 font-mono text-[11.5px] font-bold text-bear">
                          {fmtCr(s.turnoverCr)}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Left-panel hover card */}
        {hoverCardsOn && hoveredFlowStock && (
          <div className="pointer-events-none absolute left-1/2 top-1/2 z-20 w-56 -translate-x-1/2 -translate-y-1/2 rounded-xl border border-subtle bg-surface/95 p-3.5 text-[11px] shadow-2xl backdrop-blur">
            <div className="mb-1.5 text-xs font-extrabold text-ink-primary">
              {hoveredFlowStock.name}
            </div>
            <div className="space-y-1 text-[10.5px]">
              <div className="flex justify-between">
                <span className="text-ink-muted">Sector</span>
                <span className="font-semibold text-ink-primary">
                  {hoveredFlowStock.sector}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-ink-muted">Price</span>
                <span className="font-mono font-bold text-ink-primary">
                  {formatINR(hoveredFlowStock.price)}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-ink-muted">Change</span>
                <span
                  className={cn(
                    "font-mono font-bold",
                    hoveredFlowStock.changePct >= 0 ? "text-bull" : "text-bear"
                  )}
                >
                  {hoveredFlowStock.changePct >= 0 ? "+" : "−"}
                  {Math.abs(hoveredFlowStock.changePct).toFixed(2)}%
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-ink-muted">Turnover est.</span>
                <span className="font-mono text-ink-primary">
                  {fmtCr(hoveredFlowStock.turnoverCr)}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-ink-muted">Volume</span>
                <span className="font-mono text-ink-primary">
                  {hoveredFlowStock.relVol.toFixed(1)}× normal
                </span>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* ==================== RIGHT: FASTEST MOVERS BUBBLES ==================== */}
      <div className="ph-card relative flex h-full flex-col justify-between overflow-hidden p-5">
        {/* Clean benchmark top controls */}
        <div className="flex items-center justify-end gap-1.5">
          <button
            type="button"
            onClick={() => setPaused((p) => !p)}
            className="inline-flex items-center gap-1.5 rounded-full border border-subtle bg-elevated px-3 py-1 text-[11px] font-semibold text-ink-primary transition hover:border-brand/50"
          >
            {paused ? (
              <Play className="h-3 w-3 text-bull" />
            ) : (
              <Pause className="h-3 w-3 text-brand" />
            )}
            {paused ? "Play motion" : "Pause motion"}
          </button>
          <button
            type="button"
            onClick={() => {
              setHoverCardsOn((h) => !h);
              setHoveredBubbleStock(null);
            }}
            className={cn(
              "rounded-full border px-3 py-1 text-[11px] font-semibold transition",
              hoverCardsOn
                ? "border-brand/40 bg-brand/10 text-brand"
                : "border-subtle bg-elevated text-ink-muted"
            )}
          >
            Hover cards: {hoverCardsOn ? "On" : "Off"}
          </button>
        </div>

        {/* Fastest Inflows Floating Bubble Cluster (borderless like benchmark) */}
        <div className="mt-2">
          <div className="mb-1 flex items-center gap-1.5 text-xs font-bold text-bull">
            <TrendingUp className="h-3.5 w-3.5" />
            Fastest inflows
          </div>
          <div className="relative h-56 w-full">
            {AMBIENT_DOTS.map((dot, idx) => (
              <span
                key={`ad-in-${idx}`}
                aria-hidden="true"
                className="pointer-events-none absolute rounded-full bg-slate-400/25"
                style={{
                  left: `${dot.x}%`,
                  top: `${dot.y}%`,
                  width: `${dot.r * 2}px`,
                  height: `${dot.r * 2}px`,
                }}
              />
            ))}
            {inflows.length === 0 ? (
              <div className="flex h-full items-center justify-center text-xs text-ink-muted">
                No advancing stocks in this sample.
              </div>
            ) : (
              inflows.slice(0, 6).map((s, i) => {
                const slot = INFLOW_SLOTS[i % INFLOW_SLOTS.length];
                return (
                  <button
                    key={`bub-in-${s.symbol}`}
                    type="button"
                    onClick={() => onSelectSymbol?.(s.symbol, s.exchange, s.hit)}
                    onMouseEnter={() => hoverCardsOn && setHoveredBubbleStock(s)}
                    onMouseLeave={() => setHoveredBubbleStock(null)}
                    style={{
                      left: `${slot.x}%`,
                      top: `${slot.y}%`,
                      width: `${slot.size}px`,
                      height: `${slot.size}px`,
                      transform: "translate(-50%, -50%)",
                    }}
                    className="absolute flex items-center justify-center focus:outline-none"
                  >
                    {slot.doubleHalo && (
                      <span
                        className="pointer-events-none absolute -inset-2.5 rounded-full border border-emerald-400/35"
                        aria-hidden="true"
                      />
                    )}
                    <span
                      className="vtl-halo-ring absolute inset-0 rounded-full border border-emerald-400/45"
                      style={{ ["--bob-delay" as string]: `${slot.delay}s` }}
                      aria-hidden="true"
                    />
                    <span
                      className="vtl-bubble-float relative flex h-full w-full flex-col items-center justify-center rounded-full border border-emerald-400/75 bg-[radial-gradient(circle_at_35%_30%,rgba(16,185,129,0.28),rgba(6,78,59,0.42))] px-1.5 text-center shadow-[0_0_26px_rgba(16,185,129,0.24)] backdrop-blur-[2px] transition hover:scale-105"
                      style={{
                        ["--bob-y" as string]: `${slot.bob}px`,
                        ["--bob-dur" as string]: `${slot.dur}s`,
                        ["--bob-delay" as string]: `${slot.delay}s`,
                      }}
                    >
                      <span className="max-w-full truncate text-[10.5px] font-extrabold text-ink-primary dark:text-white">
                        {shortStockName(s.name, s.symbol)}
                      </span>
                      <span className="font-mono text-[9.5px] font-bold text-emerald-700 dark:text-emerald-300">
                        +{Math.abs(s.changePct).toFixed(2)}%
                      </span>
                    </span>
                  </button>
                );
              })
            )}
          </div>
        </div>

        {/* Fastest Outflows Floating Bubble Cluster (borderless like benchmark) */}
        <div className="mt-2">
          <div className="mb-1 flex items-center gap-1.5 text-xs font-bold text-bear">
            <TrendingDown className="h-3.5 w-3.5" />
            Fastest outflows
          </div>
          <div className="relative h-56 w-full">
            {AMBIENT_DOTS.map((dot, idx) => (
              <span
                key={`ad-out-${idx}`}
                aria-hidden="true"
                className="pointer-events-none absolute rounded-full bg-slate-400/20"
                style={{
                  left: `${100 - dot.x}%`,
                  top: `${dot.y}%`,
                  width: `${dot.r * 2}px`,
                  height: `${dot.r * 2}px`,
                }}
              />
            ))}
            {outflows.length === 0 ? (
              <div className="flex h-full items-center justify-center text-xs text-ink-muted">
                No declining stocks in this sample.
              </div>
            ) : (
              outflows.slice(0, 6).map((s, i) => {
                const slot = OUTFLOW_SLOTS[i % OUTFLOW_SLOTS.length];
                return (
                  <button
                    key={`bub-out-${s.symbol}`}
                    type="button"
                    onClick={() => onSelectSymbol?.(s.symbol, s.exchange, s.hit)}
                    onMouseEnter={() => hoverCardsOn && setHoveredBubbleStock(s)}
                    onMouseLeave={() => setHoveredBubbleStock(null)}
                    style={{
                      left: `${slot.x}%`,
                      top: `${slot.y}%`,
                      width: `${slot.size}px`,
                      height: `${slot.size}px`,
                      transform: "translate(-50%, -50%)",
                    }}
                    className="absolute flex items-center justify-center focus:outline-none"
                  >
                    {slot.doubleHalo && (
                      <span
                        className="pointer-events-none absolute -inset-2.5 rounded-full border border-rose-400/35"
                        aria-hidden="true"
                      />
                    )}
                    <span
                      className="vtl-halo-ring absolute inset-0 rounded-full border border-rose-400/45"
                      style={{ ["--bob-delay" as string]: `${slot.delay}s` }}
                      aria-hidden="true"
                    />
                    <span
                      className="vtl-bubble-float relative flex h-full w-full flex-col items-center justify-center rounded-full border border-rose-400/75 bg-[radial-gradient(circle_at_35%_30%,rgba(244,63,94,0.28),rgba(136,19,55,0.42))] px-1.5 text-center shadow-[0_0_26px_rgba(244,63,94,0.24)] backdrop-blur-[2px] transition hover:scale-105"
                      style={{
                        ["--bob-y" as string]: `${slot.bob}px`,
                        ["--bob-dur" as string]: `${slot.dur}s`,
                        ["--bob-delay" as string]: `${slot.delay}s`,
                      }}
                    >
                      <span className="max-w-full truncate text-[10.5px] font-extrabold text-ink-primary dark:text-white">
                        {shortStockName(s.name, s.symbol)}
                      </span>
                      <span className="font-mono text-[9.5px] font-bold text-rose-700 dark:text-rose-300">
                        −{Math.abs(s.changePct).toFixed(2)}%
                      </span>
                    </span>
                  </button>
                );
              })
            )}
          </div>
        </div>

        {/* Footer summary + collapsible "How to read this" matching benchmark */}
        <div className="mt-2 border-t border-subtle/50 pt-2.5 text-[11px] leading-relaxed text-ink-muted">
          {(fastestIn || fastestOut) && (
            <p>
              Fastest in{" "}
              {fastestIn && (
                <strong className="text-ink-primary">
                  {shortStockName(fastestIn.name, fastestIn.symbol)} +
                  {fmtCr(fastestIn.turnoverCr)}
                </strong>
              )}
              {fastestIn && fastestOut ? " · " : ""}
              {fastestOut && (
                <>
                  out{" "}
                  <strong className="text-ink-primary">
                    {shortStockName(fastestOut.name, fastestOut.symbol)} −
                    {fmtCr(fastestOut.turnoverCr)}
                  </strong>
                </>
              )}
              . Size from the latest session&apos;s biggest net turnover estimates.
            </p>
          )}
          <button
            type="button"
            onClick={() => setHowToOpen((v) => !v)}
            className="mt-1.5 inline-flex items-center gap-1 font-semibold text-brand hover:underline"
          >
            {howToOpen ? (
              <ChevronDown className="h-3.5 w-3.5" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5" />
            )}
            How to read this
          </button>
          {howToOpen && (
            <p className="mt-1.5 rounded-lg border border-subtle bg-elevated/60 p-2.5 text-[10.5px] leading-relaxed text-ink-secondary">
              Estimates are computed from delayed/EOD NSE equity quotes (price × volume
              turnover or 20D average traded value). Green represents positive price
              change turnover; red represents negative price change turnover. Larger
              bubbles indicate higher estimated rupee turnover; click any stock or
              bubble to open its full analysis drawer.
            </p>
          )}
        </div>

        {/* Right-panel hover card */}
        {hoverCardsOn && hoveredBubbleStock && (
          <div className="pointer-events-none absolute left-1/2 top-1/2 z-20 w-52 -translate-x-1/2 -translate-y-1/2 rounded-xl border border-subtle bg-surface/95 p-3 text-[11px] shadow-2xl backdrop-blur">
            <div className="mb-1 text-xs font-extrabold text-ink-primary">
              {hoveredBubbleStock.name}
            </div>
            <div className="space-y-0.5 text-[10.5px]">
              <div className="flex justify-between">
                <span className="text-ink-muted">Sector</span>
                <span className="font-semibold text-ink-primary">
                  {hoveredBubbleStock.sector}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-ink-muted">Price</span>
                <span className="font-mono font-bold text-ink-primary">
                  {formatINR(hoveredBubbleStock.price)}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-ink-muted">Change</span>
                <span
                  className={cn(
                    "font-mono font-bold",
                    hoveredBubbleStock.changePct >= 0 ? "text-bull" : "text-bear"
                  )}
                >
                  {hoveredBubbleStock.changePct >= 0 ? "+" : "−"}
                  {Math.abs(hoveredBubbleStock.changePct).toFixed(2)}%
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-ink-muted">Turnover est.</span>
                <span className="font-mono text-ink-primary">
                  {fmtCr(hoveredBubbleStock.turnoverCr)}
                </span>
              </div>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
