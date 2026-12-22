"use client";

import React, { useMemo, useState } from "react";
import { Loader2, Pause, Play, RefreshCw, TrendingDown, TrendingUp } from "lucide-react";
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
  upCount: number;
  downCount: number;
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

const BUBBLE_SLOTS: Array<{ x: number; y: number; size: number; bob: number; dur: number; delay: number }> = [
  { x: 50, y: 48, size: 96, bob: -6, dur: 4.4, delay: 0 },
  { x: 50, y: 12, size: 74, bob: -5, dur: 3.9, delay: 0.4 },
  { x: 18, y: 39, size: 76, bob: -7, dur: 4.8, delay: 0.8 },
  { x: 82, y: 38, size: 76, bob: -5, dur: 4.1, delay: 1.2 },
  { x: 26, y: 76, size: 72, bob: -6, dur: 5.0, delay: 0.6 },
  { x: 75, y: 75, size: 70, bob: -5, dur: 4.5, delay: 1.5 },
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
  const [hoveredStock, setHoveredStock] = useState<FlowStock | null>(null);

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
      { sumPct: number; count: number; inflowCr: number; outflowCr: number; up: number; down: number }
    >();

    for (const s of all) {
      const cur = sectorAgg.get(s.sector) ?? {
        sumPct: 0,
        count: 0,
        inflowCr: 0,
        outflowCr: 0,
        up: 0,
        down: 0,
      };
      cur.sumPct += s.changePct;
      cur.count += 1;
      if (s.changePct >= 0) {
        cur.inflowCr += s.turnoverCr;
        cur.up += 1;
      } else {
        cur.outflowCr += s.turnoverCr;
        cur.down += 1;
      }
      sectorAgg.set(s.sector, cur);
    }

    const sectorList: SectorSummary[] = Array.from(sectorAgg.entries())
      .map(([sector, d]) => ({
        sector,
        avgPct: d.count > 0 ? d.sumPct / d.count : 0,
        inflowCr: d.inflowCr,
        outflowCr: d.outflowCr,
        totalCr: d.inflowCr + d.outflowCr,
        upCount: d.up,
        downCount: d.down,
      }))
      .sort((a, b) => b.totalCr - a.totalCr)
      .slice(0, 12);

    const inflowList = all
      .filter((s) => s.changePct >= 0)
      .sort((a, b) => b.turnoverCr - a.turnoverCr || b.changePct - a.changePct)
      .slice(0, 7);

    const outflowList = all
      .filter((s) => s.changePct < 0)
      .sort((a, b) => b.turnoverCr - a.turnoverCr || a.changePct - b.changePct)
      .slice(0, 6);

    return {
      sectors: sectorList,
      inflows: inflowList,
      outflows: outflowList,
      inflowTotal: inflowList.reduce((acc, s) => acc + s.turnoverCr, 0),
      outflowTotal: outflowList.reduce((acc, s) => acc + s.turnoverCr, 0),
      maxSectorCr: Math.max(1, ...sectorList.map((s) => Math.max(s.inflowCr, s.outflowCr))),
    };
  }, [movers, hits]);

  const sessionLabel = asOfSession ? `Session ${asOfSession}` : "Stocks · Delayed/EOD";

  if (sectors.length === 0 && inflows.length === 0 && outflows.length === 0) {
    return (
      <section
        className="grid gap-4 xl:grid-cols-[1.45fr_0.95fr]"
        aria-label="Animated Money Flow and Fastest Movers"
      >
        <div className="ph-card p-5">
          <h2 className="text-2xl font-extrabold tracking-tight text-ink-primary">
            Money{" "}
            <span className="font-serif text-[1.9rem] font-normal italic text-brand">
              flow
            </span>
          </h2>
          <p className="mt-1 text-[11px] text-ink-muted">
            More turnover est. = bolder bar · Dot speed = relative volume · Glow = active strength
          </p>
          <div className="mt-6 flex min-h-[180px] flex-col items-center justify-center gap-2.5 rounded-2xl border border-subtle bg-elevated/40 p-6 text-center text-xs text-ink-muted">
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
                    className="inline-flex items-center gap-1.5 rounded-lg bg-brand px-3 py-1.5 text-xs font-bold text-white hover:bg-[#175BB5]"
                  >
                    <RefreshCw className="h-3.5 w-3.5" /> Retry load
                  </button>
                )}
              </>
            )}
          </div>
        </div>
        <div className="ph-card p-5">
          <h2 className="text-2xl font-extrabold tracking-tight text-ink-primary">
            Fastest{" "}
            <span className="font-serif text-[1.9rem] font-normal italic text-brand">
              movers
            </span>
          </h2>
          <div className="mt-6 flex min-h-[180px] flex-col items-center justify-center gap-2 rounded-2xl border border-subtle bg-elevated/40 p-6 text-center text-xs text-ink-muted">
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

  return (
    <section
      className={cn(
        "grid gap-4 xl:grid-cols-[1.45fr_0.95fr]",
        paused && "vtl-motion-paused"
      )}
      aria-label="Animated Money Flow and Fastest Movers"
    >
      {/* ==================== LEFT: MONEY FLOW ==================== */}
      <div className="ph-card relative flex flex-col justify-between overflow-hidden p-5">
        {/* Header */}
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <h2 className="text-2xl font-extrabold tracking-tight text-ink-primary">
                Money{" "}
                <span className="font-serif text-[1.9rem] font-normal italic text-brand">
                  flow
                </span>
              </h2>
              <span className="rounded-full border border-subtle bg-elevated px-2.5 py-0.5 font-mono text-[10px] font-bold text-ink-secondary">
                {sessionLabel}
              </span>
            </div>
            <p className="mt-1 text-[11px] text-ink-muted">
              More turnover est. = bolder bar · Dot speed = relative volume · Glow = active strength
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setPaused((p) => !p)}
              className="inline-flex items-center gap-1.5 rounded-full border border-subtle bg-elevated px-3 py-1 text-[11px] font-semibold text-ink-primary transition hover:border-brand/50"
            >
              {paused ? <Play className="h-3 w-3 text-bull" /> : <Pause className="h-3 w-3 text-brand" />}
              {paused ? "Play motion" : "Pause motion"}
            </button>
            <button
              type="button"
              onClick={() => setHoverCardsOn((h) => !h)}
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
        <div className="mt-5 grid items-stretch gap-4 md:grid-cols-[0.95fr_88px_1.25fr]">
          {/* Left: Sectors + dual inflow/outflow bars */}
          <div className="space-y-2">
            {sectors.map((sec) => {
              const greenW = Math.max(4, Math.min(100, (sec.inflowCr / maxSectorCr) * 100));
              const redW = Math.max(4, Math.min(100, (sec.outflowCr / maxSectorCr) * 100));
              const up = sec.avgPct >= 0;
              return (
                <div
                  key={sec.sector}
                  className="grid grid-cols-[minmax(0,1fr)_56px_54px] items-center gap-2 text-[11px]"
                >
                  <div className="min-w-0">
                    <div className="truncate font-bold text-ink-primary">{sec.sector}</div>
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
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-elevated">
                      <div
                        className="h-full rounded-full bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.55)]"
                        style={{ width: `${sec.inflowCr > 0 ? greenW : 0}%` }}
                      />
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-elevated">
                      <div
                        className="h-full rounded-full bg-rose-500 shadow-[0_0_8px_rgba(244,63,94,0.55)]"
                        style={{ width: `${sec.outflowCr > 0 ? redW : 0}%` }}
                      />
                    </div>
                  </div>
                  <div className="text-right font-mono text-[9.5px] leading-tight">
                    <div className="text-bull">{fmtCr(sec.inflowCr)}</div>
                    <div className="text-bear">{fmtCr(sec.outflowCr)}</div>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Center: Glowing vertical inflow/outflow spine + animated dotted flow lines */}
          <div className="relative hidden md:flex flex-col items-stretch justify-between py-2">
            <div className="relative flex flex-1 flex-col items-start justify-around">
              <div className="vtl-flow-spine absolute bottom-1 left-0 top-1 w-2.5 rounded-full bg-gradient-to-b from-emerald-400 to-emerald-600 shadow-[0_0_16px_rgba(16,185,129,0.65)]" />
              {inflows.map((s) => {
                const dur = Math.max(0.55, Math.min(2.2, 1.5 / Math.max(0.5, s.relVol)));
                return (
                  <svg
                    key={`line-in-${s.symbol}`}
                    viewBox="0 0 88 12"
                    className="h-3 w-full overflow-visible"
                    aria-hidden="true"
                  >
                    <line
                      x1="8"
                      y1="6"
                      x2="86"
                      y2="6"
                      stroke="rgba(16,185,129,0.22)"
                      strokeWidth="1.5"
                    />
                    <line
                      x1="8"
                      y1="6"
                      x2="86"
                      y2="6"
                      stroke="#34d399"
                      strokeWidth="3"
                      className="vtl-flow-dotline"
                      style={{ ["--flow-dur" as string]: `${dur}s` }}
                    />
                  </svg>
                );
              })}
            </div>
            <div className="relative mt-4 flex flex-1 flex-col items-start justify-around">
              <div className="vtl-flow-spine absolute bottom-1 left-0 top-1 w-2.5 rounded-full bg-gradient-to-b from-rose-500 to-rose-700 shadow-[0_0_16px_rgba(244,63,94,0.65)]" />
              {outflows.map((s) => {
                const dur = Math.max(0.55, Math.min(2.2, 1.5 / Math.max(0.5, s.relVol)));
                return (
                  <svg
                    key={`line-out-${s.symbol}`}
                    viewBox="0 0 88 12"
                    className="h-3 w-full overflow-visible"
                    aria-hidden="true"
                  >
                    <line
                      x1="8"
                      y1="6"
                      x2="86"
                      y2="6"
                      stroke="rgba(244,63,94,0.22)"
                      strokeWidth="1.5"
                    />
                    <line
                      x1="8"
                      y1="6"
                      x2="86"
                      y2="6"
                      stroke="#fb7185"
                      strokeWidth="3"
                      className="vtl-flow-dotline"
                      style={{ ["--flow-dur" as string]: `${dur}s` }}
                    />
                  </svg>
                );
              })}
            </div>
          </div>

          {/* Right: Top INFLOW & OUTFLOW stocks */}
          <div className="flex flex-col justify-between gap-4">
            {/* INFLOW group */}
            <div>
              <div className="mb-2 flex items-baseline justify-between gap-2 border-b border-emerald-500/20 pb-1">
                <span className="inline-flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-ink-muted">
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 vtl-pulse" />
                  Inflow est.
                </span>
                <span className="font-mono text-base font-extrabold text-bull">
                  {fmtCr(inflowTotal)}
                </span>
              </div>
              <div className="space-y-1">
                {inflows.map((s) => (
                  <button
                    key={`in-${s.symbol}`}
                    type="button"
                    onMouseEnter={() => hoverCardsOn && setHoveredStock(s)}
                    onMouseLeave={() => setHoveredStock(null)}
                    onClick={() => onSelectSymbol?.(s.symbol, s.exchange, s.hit)}
                    className="group flex w-full items-center justify-between gap-2 rounded-lg px-2 py-1 text-left transition hover:bg-emerald-500/10"
                  >
                    <span className="flex min-w-0 items-center gap-2">
                      <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400" />
                      <span className="truncate text-xs font-bold text-ink-primary group-hover:text-bull">
                        {s.name}
                      </span>
                    </span>
                    <span className="shrink-0 font-mono text-xs font-bold text-bull">
                      {fmtCr(s.turnoverCr)}
                    </span>
                  </button>
                ))}
              </div>
            </div>

            {/* OUTFLOW group */}
            <div>
              <div className="mb-2 flex items-baseline justify-between gap-2 border-b border-rose-500/20 pb-1">
                <span className="inline-flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-ink-muted">
                  <span className="h-1.5 w-1.5 rounded-full bg-rose-400" />
                  Outflow est.
                </span>
                <span className="font-mono text-base font-extrabold text-bear">
                  {fmtCr(outflowTotal)}
                </span>
              </div>
              <div className="space-y-1">
                {outflows.map((s) => (
                  <button
                    key={`out-${s.symbol}`}
                    type="button"
                    onMouseEnter={() => hoverCardsOn && setHoveredStock(s)}
                    onMouseLeave={() => setHoveredStock(null)}
                    onClick={() => onSelectSymbol?.(s.symbol, s.exchange, s.hit)}
                    className="group flex w-full items-center justify-between gap-2 rounded-lg px-2 py-1 text-left transition hover:bg-rose-500/10"
                  >
                    <span className="flex min-w-0 items-center gap-2">
                      <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-rose-400" />
                      <span className="truncate text-xs font-bold text-ink-primary group-hover:text-bear">
                        {s.name}
                      </span>
                    </span>
                    <span className="shrink-0 font-mono text-xs font-bold text-bear">
                      {fmtCr(s.turnoverCr)}
                    </span>
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>

        {/* Floating info bar on hover */}
        {hoverCardsOn && hoveredStock && (
          <div className="pointer-events-none absolute bottom-3 right-3 z-20 w-56 rounded-xl border border-subtle bg-surface/95 p-3 text-[11px] shadow-xl backdrop-blur">
            <div className="flex items-center justify-between gap-2 font-bold text-ink-primary">
              <span className="font-mono">{hoveredStock.symbol}</span>
              <span
                className={cn(
                  "font-mono",
                  hoveredStock.changePct >= 0 ? "text-bull" : "text-bear"
                )}
              >
                {hoveredStock.changePct >= 0 ? "+" : "−"}
                {Math.abs(hoveredStock.changePct).toFixed(2)}%
              </span>
            </div>
            <div className="mt-1 space-y-0.5 text-[10px] text-ink-secondary">
              <div className="flex justify-between">
                <span>Price</span>
                <span className="font-mono font-semibold text-ink-primary">
                  {formatINR(hoveredStock.price)}
                </span>
              </div>
              <div className="flex justify-between">
                <span>Turnover est.</span>
                <span className="font-mono">{fmtCr(hoveredStock.turnoverCr)}</span>
              </div>
              <div className="flex justify-between">
                <span>Rel. Volume</span>
                <span className="font-mono">{hoveredStock.relVol.toFixed(2)}×</span>
              </div>
              <div className="flex justify-between">
                <span>Sector</span>
                <span className="truncate pl-2">{hoveredStock.sector}</span>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* ==================== RIGHT: FASTEST MOVERS BUBBLES ==================== */}
      <div className="ph-card relative flex flex-col justify-between overflow-hidden p-5">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-2xl font-extrabold tracking-tight text-ink-primary">
                Fastest{" "}
                <span className="font-serif text-[1.9rem] font-normal italic text-brand">
                  movers
                </span>
              </h2>
            </div>
            <span className="mt-1 inline-block rounded-full border border-subtle bg-elevated px-2.5 py-0.5 font-mono text-[10px] font-bold text-ink-secondary">
              {sessionLabel}
            </span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            <button
              type="button"
              onClick={() => setPaused((p) => !p)}
              className="inline-flex items-center gap-1 rounded-full border border-subtle bg-elevated px-2.5 py-1 text-[10.5px] font-semibold text-ink-primary hover:border-brand/50"
            >
              {paused ? <Play className="h-3 w-3 text-bull" /> : <Pause className="h-3 w-3 text-brand" />}
              {paused ? "Play" : "Pause"}
            </button>
            <button
              type="button"
              onClick={() => setHoverCardsOn((h) => !h)}
              className={cn(
                "rounded-full border px-2.5 py-1 text-[10.5px] font-semibold",
                hoverCardsOn
                  ? "border-brand/40 bg-brand/10 text-brand"
                  : "border-subtle bg-elevated text-ink-muted"
              )}
            >
              Hover: {hoverCardsOn ? "On" : "Off"}
            </button>
          </div>
        </div>

        {/* Fastest Inflows Bubble Cluster */}
        <div className="mt-4">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-bold text-bull">
            <TrendingUp className="h-3.5 w-3.5" />
            Fastest inflows
          </div>
          <div className="relative h-56 w-full overflow-hidden rounded-2xl border border-emerald-500/15 bg-emerald-500/[0.03]">
            {inflows.slice(0, 6).map((s, i) => {
              const slot = BUBBLE_SLOTS[i % BUBBLE_SLOTS.length];
              return (
                <button
                  key={`bub-in-${s.symbol}`}
                  type="button"
                  onClick={() => onSelectSymbol?.(s.symbol, s.exchange, s.hit)}
                  onMouseEnter={() => hoverCardsOn && setHoveredStock(s)}
                  onMouseLeave={() => setHoveredStock(null)}
                  style={{
                    left: `${slot.x}%`,
                    top: `${slot.y}%`,
                    width: `${slot.size}px`,
                    height: `${slot.size}px`,
                    transform: "translate(-50%, -50%)",
                    ["--bob-y" as string]: `${slot.bob}px`,
                    ["--bob-dur" as string]: `${slot.dur}s`,
                    ["--bob-delay" as string]: `${slot.delay}s`,
                  }}
                  className="absolute flex items-center justify-center focus:outline-none"
                >
                  <span
                    className="vtl-halo-ring absolute inset-0 rounded-full border border-emerald-400/50"
                    style={{ ["--bob-delay" as string]: `${slot.delay}s` }}
                    aria-hidden="true"
                  />
                  <span
                    className="vtl-bubble-float relative flex h-full w-full flex-col items-center justify-center rounded-full border border-emerald-400/70 bg-gradient-to-br from-emerald-500/30 to-emerald-900/50 px-1.5 text-center shadow-[0_0_24px_rgba(16,185,129,0.28)] backdrop-blur-sm transition hover:scale-105"
                    style={{
                      ["--bob-y" as string]: `${slot.bob}px`,
                      ["--bob-dur" as string]: `${slot.dur}s`,
                      ["--bob-delay" as string]: `${slot.delay}s`,
                    }}
                  >
                    <span className="max-w-full truncate font-mono text-[10px] font-extrabold text-ink-primary dark:text-white">
                      {s.symbol}
                    </span>
                    <span className="font-mono text-[9.5px] font-bold text-emerald-700 dark:text-emerald-300">
                      +{Math.abs(s.changePct).toFixed(2)}%
                    </span>
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Fastest Outflows Bubble Cluster */}
        <div className="mt-4">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-bold text-bear">
            <TrendingDown className="h-3.5 w-3.5" />
            Fastest outflows
          </div>
          <div className="relative h-56 w-full overflow-hidden rounded-2xl border border-rose-500/15 bg-rose-500/[0.03]">
            {outflows.slice(0, 6).map((s, i) => {
              const slot = BUBBLE_SLOTS[i % BUBBLE_SLOTS.length];
              return (
                <button
                  key={`bub-out-${s.symbol}`}
                  type="button"
                  onClick={() => onSelectSymbol?.(s.symbol, s.exchange, s.hit)}
                  onMouseEnter={() => hoverCardsOn && setHoveredStock(s)}
                  onMouseLeave={() => setHoveredStock(null)}
                  style={{
                    left: `${slot.x}%`,
                    top: `${slot.y}%`,
                    width: `${slot.size}px`,
                    height: `${slot.size}px`,
                    transform: "translate(-50%, -50%)",
                    ["--bob-y" as string]: `${slot.bob}px`,
                    ["--bob-dur" as string]: `${slot.dur}s`,
                    ["--bob-delay" as string]: `${slot.delay}s`,
                  }}
                  className="absolute flex items-center justify-center focus:outline-none"
                >
                  <span
                    className="vtl-halo-ring absolute inset-0 rounded-full border border-rose-400/50"
                    style={{ ["--bob-delay" as string]: `${slot.delay}s` }}
                    aria-hidden="true"
                  />
                  <span
                    className="vtl-bubble-float relative flex h-full w-full flex-col items-center justify-center rounded-full border border-rose-400/70 bg-gradient-to-br from-rose-500/30 to-rose-900/50 px-1.5 text-center shadow-[0_0_24px_rgba(244,63,94,0.28)] backdrop-blur-sm transition hover:scale-105"
                    style={{
                      ["--bob-y" as string]: `${slot.bob}px`,
                      ["--bob-dur" as string]: `${slot.dur}s`,
                      ["--bob-delay" as string]: `${slot.delay}s`,
                    }}
                  >
                    <span className="max-w-full truncate font-mono text-[10px] font-extrabold text-ink-primary dark:text-white">
                      {s.symbol}
                    </span>
                    <span className="font-mono text-[9.5px] font-bold text-rose-700 dark:text-rose-300">
                      −{Math.abs(s.changePct).toFixed(2)}%
                    </span>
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
