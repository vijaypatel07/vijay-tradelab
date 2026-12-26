"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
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
import { HelpTipTrigger } from "@/components/HelpTip";
import { cn } from "@/lib/cn";
import { formatINR, toNum } from "@/lib/format";
import type {
  FlowTimeframe,
  MarketFlowResponse,
  QuoteSnapshot,
  Sp1ScreenerHit,
} from "@/types/api";

interface MoneyFlowAndMoversProps {
  movers: QuoteSnapshot[];
  hits: Sp1ScreenerHit[];
  asOfSession?: string | null;
  loading?: boolean;
  flowData?: MarketFlowResponse | null;
  flowLoading?: boolean;
  timeframe?: FlowTimeframe;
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
  surge?: boolean;
  lineDensity?: number;
  bubbleSize?: number;
  hit?: Sp1ScreenerHit;
}

interface SectorSummary {
  sector: string;
  avgPct: number;
  inflowCr: number;
  outflowCr: number;
  totalCr: number;
  relVol: number;
  surge?: boolean;
  lineDensity?: number;
}

interface FlowGeometry {
  width: number;
  height: number;
  spineX: number;
  greenSpineTop: number;
  greenSpineBottom: number;
  redSpineTop: number;
  redSpineBottom: number;
  sectorAnchors: Array<{ x: number; greenY: number; redY: number }>;
  inflowDots: Array<{ x: number; y: number }>;
  outflowDots: Array<{ x: number; y: number }>;
}

function fmtCr(v: number): string {
  if (!Number.isFinite(v) || v <= 0) return "₹0 cr";
  if (v >= 100) return `₹${Math.round(v).toLocaleString("en-IN")} cr`;
  return `₹${v.toFixed(1)} cr`;
}

function fmtSessionBadge(raw?: string | null): string {
  if (!raw) return "Delayed · EOD";
  const date = new Date(raw.length === 10 ? `${raw}T00:00:00` : raw);
  if (Number.isNaN(date.getTime())) return raw;
  const formatted = new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "numeric",
    month: "short",
  }).format(date);
  return `Session ${formatted} · 9:15–3:30`;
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

function SnowflakeMark({
  className,
  size = 14,
}: {
  className?: string;
  size?: number;
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden="true"
      className={cn("pointer-events-none select-none", className)}
    >
      <g stroke="currentColor" strokeWidth="1.6" strokeLinecap="round">
        <line x1="12" y1="2.5" x2="12" y2="21.5" />
        <line x1="3.8" y1="7.2" x2="20.2" y2="16.8" />
        <line x1="20.2" y1="7.2" x2="3.8" y2="16.8" />
      </g>
    </svg>
  );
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
  { x: 42, y: 20, size: 70, bob: -6, dur: 4.8, delay: 0.75 },
  { x: 18, y: 42, size: 68, bob: -5, dur: 4.2, delay: 1.0 },
  { x: 34, y: 68, size: 74, bob: -6, dur: 5.0, delay: 0.55 },
  { x: 54, y: 50, size: 80, bob: -5, dur: 4.1, delay: 0.25, doubleHalo: true },
  { x: 80, y: 40, size: 96, bob: -6, dur: 4.6, delay: 0.0, doubleHalo: true },
  { x: 68, y: 78, size: 68, bob: -5, dur: 4.4, delay: 1.3 },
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
  { x: 36, y: 18, size: 66, bob: -5, dur: 4.1, delay: 1.1 },
  { x: 74, y: 38, size: 78, bob: -5, dur: 4.2, delay: 0.6 },
  { x: 24, y: 46, size: 74, bob: -7, dur: 4.9, delay: 0.85 },
  { x: 48, y: 48, size: 88, bob: -6, dur: 4.4, delay: 0.1, doubleHalo: true },
  { x: 66, y: 72, size: 68, bob: -6, dur: 4.7, delay: 0.45 },
  { x: 26, y: 79, size: 64, bob: -5, dur: 4.3, delay: 1.45 },
];

const AMBIENT_DOTS: Array<{ x: number; y: number; r: number }> = [
  { x: 12, y: 16, r: 2.2 },
  { x: 89, y: 18, r: 1.8 },
  { x: 92, y: 62, r: 2.2 },
  { x: 10, y: 74, r: 1.8 },
  { x: 62, y: 12, r: 1.6 },
];

export function MoneyFlowAndMovers({
  movers,
  hits,
  asOfSession,
  loading = false,
  flowData = null,
  flowLoading = false,
  timeframe = "daily",
  onRetry,
  onSelectSymbol,
}: MoneyFlowAndMoversProps) {
  const [paused, setPaused] = useState(false);
  const [hoverCardsOn, setHoverCardsOn] = useState(true);
  const [howToOpen, setHowToOpen] = useState(false);
  const [hoveredFlowStock, setHoveredFlowStock] = useState<FlowStock | null>(null);
  const [hoveredBubbleStock, setHoveredBubbleStock] = useState<FlowStock | null>(null);
  const [hoveredSector, setHoveredSector] = useState<string | null>(null);

  const stageRef = useRef<HTMLDivElement | null>(null);
  const spineColRef = useRef<HTMLDivElement | null>(null);
  const sectorRowRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const inflowDotRefs = useRef<Array<HTMLSpanElement | null>>([]);
  const outflowDotRefs = useRef<Array<HTMLSpanElement | null>>([]);
  const [geometry, setGeometry] = useState<FlowGeometry | null>(null);

  const { sectors, inflows, outflows, inflowTotal, outflowTotal, maxSectorCr } = useMemo(() => {
    if (flowData && flowData.status === "OK" && flowData.sectors.length > 0) {
      const sectorList: SectorSummary[] = flowData.sectors.slice(0, 15).map((s) => ({
        sector: s.sector,
        avgPct: s.avg_pct,
        inflowCr: s.inflow_cr,
        outflowCr: s.outflow_cr,
        totalCr: s.total_cr,
        relVol: s.rel_volume || 1,
        surge: s.surge,
        lineDensity: s.line_density,
      }));
      const mapStock = (s: MarketFlowResponse["inflows"][number]): FlowStock => ({
        symbol: s.symbol,
        name: s.name || s.symbol,
        sector: s.sector,
        exchange: s.exchange,
        price: s.price,
        changePct: s.pct_change,
        turnoverCr: s.turnover_cr,
        relVol: s.rel_volume || 1,
        surge: s.surge,
        lineDensity: s.line_density,
        bubbleSize: s.bubble_size,
        hit: hits.find((h) => h.symbol === s.symbol),
      });
      return {
        sectors: sectorList,
        inflows: flowData.inflows.slice(0, 8).map(mapStock),
        outflows: flowData.outflows.slice(0, 8).map(mapStock),
        inflowTotal: flowData.inflow_total_cr,
        outflowTotal: flowData.outflow_total_cr,
        maxSectorCr: Math.max(1, ...sectorList.map((s) => Math.max(s.inflowCr, s.outflowCr))),
      };
    }

    if (flowData && flowData.status === "INSUFFICIENT_HISTORY") {
      return {
        sectors: [],
        inflows: [],
        outflows: [],
        inflowTotal: 0,
        outflowTotal: 0,
        maxSectorCr: 1,
      };
    }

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
      { sumPct: number; count: number; inflowCr: number; outflowCr: number; sumRelVol: number }
    >();

    for (const s of all) {
      const cur = sectorAgg.get(s.sector) ?? {
        sumPct: 0,
        count: 0,
        inflowCr: 0,
        outflowCr: 0,
        sumRelVol: 0,
      };
      cur.sumPct += s.changePct;
      cur.count += 1;
      cur.sumRelVol += s.relVol;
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
        relVol: d.count > 0 ? d.sumRelVol / d.count : 1,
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
  }, [flowData, movers, hits]);

  const measureGeometry = useCallback(() => {
    const stage = stageRef.current;
    const spineCol = spineColRef.current;
    if (!stage || !spineCol || sectors.length === 0) {
      setGeometry(null);
      return;
    }

    const stageRect = stage.getBoundingClientRect();
    const spineRect = spineCol.getBoundingClientRect();
    if (stageRect.width === 0 || stageRect.height === 0 || spineRect.width === 0) return;

    const spineX = spineRect.left + spineRect.width / 2 - stageRect.left;

    const sectorAnchors = sectors.map((_, i) => {
      const el = sectorRowRefs.current[i];
      if (!el) return { x: 0, greenY: 0, redY: 0 };
      const r = el.getBoundingClientRect();
      const midY = r.top + r.height / 2 - stageRect.top;
      return {
        x: r.right - stageRect.left + 2,
        greenY: midY - 4,
        redY: midY + 4,
      };
    });

    const inflowDots = inflows.map((_, i) => {
      const el = inflowDotRefs.current[i];
      if (!el) return { x: 0, y: 0 };
      const r = el.getBoundingClientRect();
      return {
        x: r.left + r.width / 2 - stageRect.left,
        y: r.top + r.height / 2 - stageRect.top,
      };
    });

    const outflowDots = outflows.map((_, i) => {
      const el = outflowDotRefs.current[i];
      if (!el) return { x: 0, y: 0 };
      const r = el.getBoundingClientRect();
      return {
        x: r.left + r.width / 2 - stageRect.left,
        y: r.top + r.height / 2 - stageRect.top,
      };
    });

    const greenSpineTop =
      inflowDots.length > 0 ? Math.max(8, inflowDots[0].y - 10) : 12;
    const greenSpineBottom =
      inflowDots.length > 0
        ? inflowDots[inflowDots.length - 1].y + 10
        : stageRect.height * 0.46;

    const redSpineTop =
      outflowDots.length > 0
        ? outflowDots[0].y - 10
        : stageRect.height * 0.54;
    const redSpineBottom =
      outflowDots.length > 0
        ? Math.min(stageRect.height - 8, outflowDots[outflowDots.length - 1].y + 10)
        : stageRect.height - 12;

    setGeometry({
      width: stageRect.width,
      height: stageRect.height,
      spineX,
      greenSpineTop,
      greenSpineBottom,
      redSpineTop,
      redSpineBottom,
      sectorAnchors,
      inflowDots,
      outflowDots,
    });
  }, [sectors, inflows, outflows]);

  useEffect(() => {
    if (sectors.length === 0) return;
    const raf = window.requestAnimationFrame(() => measureGeometry());
    const stage = stageRef.current;
    let ro: ResizeObserver | null = null;
    if (stage && typeof ResizeObserver !== "undefined") {
      ro = new ResizeObserver(() => measureGeometry());
      ro.observe(stage);
      if (spineColRef.current) ro.observe(spineColRef.current);
    }
    window.addEventListener("resize", measureGeometry);
    return () => {
      window.cancelAnimationFrame(raf);
      ro?.disconnect();
      window.removeEventListener("resize", measureGeometry);
    };
  }, [sectors, inflows, outflows, measureGeometry]);

  const focusSector = hoveredSector ?? hoveredFlowStock?.sector ?? null;
  const sessionLabel = flowData?.period_label || fmtSessionBadge(asOfSession);
  const footerPhrase =
    flowData?.footer_period_phrase ||
    (timeframe === "weekly"
      ? "this week"
      : timeframe === "monthly"
        ? "this month"
        : "this session");

  const moneyFlowTooltip = (
    <HelpTipTrigger
      title="Money flow"
      body="Sector-to-stock money flow for the selected period. More lines = bigger ₹ flow, faster dots = higher volume vs baseline, glow = surge."
      ariaLabel="About Money flow"
    />
  );

  const fastestMoversTooltip = (
    <HelpTipTrigger
      title="Fastest movers"
      body="Top inflow (green) and outflow (red) stocks for the selected period. Bubble size = flow size; % inside = period price change."
      ariaLabel="About Fastest movers"
    />
  );

  if (sectors.length === 0 && inflows.length === 0 && outflows.length === 0) {
    const insufficient = flowData?.status === "INSUFFICIENT_HISTORY";
    return (
      <section
        className="grid gap-4 xl:grid-cols-[1.65fr_0.95fr]"
        aria-label="Animated Money Flow and Fastest Movers"
      >
        <div className="ph-card p-5">
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="text-[1.6rem] font-bold leading-none tracking-tight text-ink-primary">
              Money{" "}
              <span className="font-serif text-[2rem] font-normal italic text-[#A5B4FC]">
                flow
              </span>
            </h2>
            {moneyFlowTooltip}
            <span className="rounded-full bg-[#23264A] px-2.5 py-1 text-[10.5px] font-medium text-[#A5B4FC]">
              {sessionLabel}
            </span>
          </div>
          <div className="mt-5 flex min-h-[220px] flex-col items-center justify-center gap-2.5 rounded-2xl border border-subtle bg-elevated/40 p-6 text-center text-xs text-ink-muted">
            {loading || flowLoading ? (
              <>
                <Loader2 className="h-5 w-5 animate-spin text-brand" />
                <span>Loading NSE sector &amp; stock flow animation…</span>
              </>
            ) : insufficient && flowData ? (
              <>
                <span className="font-semibold text-ink-secondary">
                  Collecting history: {flowData.sessions_available}/{flowData.sessions_required} sessions
                </span>
                <span className="max-w-sm text-[11px] text-ink-muted">
                  Waiting for {flowData.sessions_required} completed trading sessions. No fabricated data is shown.
                </span>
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
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="text-[1.6rem] font-bold leading-none tracking-tight text-ink-primary">
              Fastest{" "}
              <span className="font-serif text-[2rem] font-normal italic text-[#A5B4FC]">
                movers
              </span>
            </h2>
            {fastestMoversTooltip}
          </div>
          <div className="mt-5 flex min-h-[220px] flex-col items-center justify-center gap-2 rounded-2xl border border-subtle bg-elevated/40 p-6 text-center text-xs text-ink-muted">
            {loading || flowLoading ? (
              <>
                <Loader2 className="h-5 w-5 animate-spin text-brand" />
                <span>Loading inflow &amp; outflow bubble clusters…</span>
              </>
            ) : insufficient && flowData ? (
              <span>
                Collecting history: {flowData.sessions_available}/{flowData.sessions_required} sessions
              </span>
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
  const hoveredSectorSummary = hoveredSector
    ? sectors.find((s) => s.sector === hoveredSector) ?? null
    : null;

  return (
    <section
      className={cn(
        "grid items-stretch gap-4 xl:grid-cols-[1.65fr_0.95fr]",
        paused && "vtl-motion-paused"
      )}
      aria-label="Animated Money Flow and Fastest Movers"
    >
      {/* ==================== LEFT: MONEY FLOW ==================== */}
      <div className="ph-card relative flex h-full flex-col justify-between overflow-hidden p-5">
        {/* Subtle decorative snowflake sparkles */}
        <SnowflakeMark
          size={13}
          className="absolute left-[11%] top-[16%] text-indigo-300/25"
        />
        <SnowflakeMark
          size={15}
          className="absolute right-[26%] top-[34%] text-indigo-300/25"
        />
        <SnowflakeMark
          size={11}
          className="absolute bottom-[18%] left-[44%] text-sky-300/20"
        />

        {/* Header & controls */}
        <div className="relative z-10 space-y-2.5">
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="text-[1.55rem] font-bold leading-none tracking-tight text-ink-primary">
              Money{" "}
              <span className="font-serif text-[2rem] font-normal italic text-[#A5B4FC]">
                flow
              </span>
            </h2>
            {moneyFlowTooltip}
            <span className="rounded-full bg-[#23264A] px-2.5 py-1 text-[10.5px] font-medium text-[#A5B4FC]">
              {sessionLabel}
            </span>
            {flowLoading && (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-brand" aria-label="Refreshing flow" />
            )}
            <p className="text-[11px] text-ink-muted">
              More lines = more ₹ · Dot speed = volume vs normal · Glow = surge
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-end gap-1.5">
            <button
              type="button"
              onClick={() => setPaused((p) => !p)}
              className="inline-flex items-center gap-1.5 rounded-full border border-subtle bg-elevated px-3 py-1 text-[11px] font-semibold text-ink-primary transition hover:border-brand/50"
            >
              {paused ? (
                <Play className="h-3 w-3 text-[#2DD4A8]" />
              ) : (
                <Pause className="h-3 w-3 text-[#A5B4FC]" />
              )}
              {paused ? "Resume motion" : "Pause motion"}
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
                  ? "border-brand/45 bg-brand/10 text-[#6B8AFD]"
                  : "border-subtle bg-elevated text-ink-muted"
              )}
            >
              Hover cards: {hoverCardsOn ? "On" : "Off"}
            </button>
          </div>
        </div>

        {/* 3-Column Sankey Flow Stage */}
        <div
          ref={stageRef}
          className="relative z-10 mt-3 grid flex-1 items-stretch gap-2 md:grid-cols-[minmax(195px,0.95fr)_minmax(145px,1fr)_minmax(195px,1.05fr)]"
        >
          {/* Dynamic full-stage SVG for curved dotted flows + central spines */}
          {geometry && (
            <svg
              viewBox={`0 0 ${geometry.width} ${geometry.height}`}
              className="pointer-events-none absolute inset-0 z-0 hidden h-full w-full md:block"
              aria-hidden="true"
            >
              <defs>
                <filter id="vtl-glow-green" x="-30%" y="-30%" width="160%" height="160%">
                  <feGaussianBlur stdDeviation="3.5" result="blur" />
                  <feMerge>
                    <feMergeNode in="blur" />
                    <feMergeNode in="SourceGraphic" />
                  </feMerge>
                </filter>
                <filter id="vtl-glow-red" x="-30%" y="-30%" width="160%" height="160%">
                  <feGaussianBlur stdDeviation="3.5" result="blur" />
                  <feMerge>
                    <feMergeNode in="blur" />
                    <feMergeNode in="SourceGraphic" />
                  </feMerge>
                </filter>
              </defs>

              {/* Left column: BOTH green & red curved flows from each sector -> central spines */}
              {sectors.map((sec, i) => {
                const anchor = geometry.sectorAnchors[i];
                if (!anchor || anchor.x === 0) return null;
                const dimmed = focusSector !== null && focusSector !== sec.sector;
                const dur = Math.max(0.7, Math.min(2.3, 1.45 / Math.max(0.5, sec.relVol)));
                const greenRatio = sec.inflowCr / maxSectorCr;
                const redRatio = sec.outflowCr / maxSectorCr;
                const greenLines = sec.inflowCr > 0 ? Math.max(1, Math.min(3, Math.ceil(greenRatio * 3))) : 0;
                const redLines = sec.outflowCr > 0 ? Math.max(1, Math.min(3, Math.ceil(redRatio * 3))) : 0;
                const gSpan = Math.max(10, geometry.greenSpineBottom - geometry.greenSpineTop);
                const rSpan = Math.max(10, geometry.redSpineBottom - geometry.redSpineTop);
                const frac = (i + 0.5) / Math.max(1, sectors.length);
                const spineLeftX = geometry.spineX - 4;
                const cpX = anchor.x + (spineLeftX - anchor.x) * 0.5;

                return (
                  <g
                    key={`sec-curves-${sec.sector}`}
                    style={{
                      opacity: dimmed ? 0.08 : 0.92,
                      transition: "opacity 180ms ease",
                    }}
                  >
                    {Array.from({ length: greenLines }).map((_, li) => {
                      const offset = (li - (greenLines - 1) / 2) * 3.5;
                      const targetY =
                        geometry.greenSpineTop + 6 + frac * (gSpan - 12) + offset * 0.6;
                      const d = `M ${anchor.x} ${anchor.greenY + offset * 0.45} C ${cpX} ${anchor.greenY + offset * 0.45}, ${cpX} ${targetY}, ${spineLeftX} ${targetY}`;
                      return (
                        <g key={`sg-${sec.sector}-${li}`}>
                          <path
                            d={d}
                            fill="none"
                            stroke="rgba(45,212,168,0.22)"
                            strokeWidth={1 + greenRatio * 0.9}
                          />
                          <path
                            d={d}
                            fill="none"
                            stroke="#2DD4A8"
                            strokeWidth={1.3 + greenRatio * 0.8}
                            className="vtl-flow-dotline"
                            style={{ ["--flow-dur" as string]: `${dur + li * 0.14}s` }}
                          />
                        </g>
                      );
                    })}

                    {Array.from({ length: redLines }).map((_, li) => {
                      const offset = (li - (redLines - 1) / 2) * 3.5;
                      const targetY =
                        geometry.redSpineTop + 6 + frac * (rSpan - 12) + offset * 0.6;
                      const d = `M ${anchor.x} ${anchor.redY + offset * 0.45} C ${cpX} ${anchor.redY + offset * 0.45}, ${cpX} ${targetY}, ${spineLeftX} ${targetY}`;
                      return (
                        <g key={`sr-${sec.sector}-${li}`}>
                          <path
                            d={d}
                            fill="none"
                            stroke="rgba(255,92,108,0.2)"
                            strokeWidth={1 + redRatio * 0.9}
                          />
                          <path
                            d={d}
                            fill="none"
                            stroke="#FF5C6C"
                            strokeWidth={1.3 + redRatio * 0.8}
                            className="vtl-flow-dotline"
                            style={{ ["--flow-dur" as string]: `${dur + li * 0.16}s` }}
                          />
                        </g>
                      );
                    })}
                  </g>
                );
              })}

              {/* Central glowing vertical spines */}
              {inflows.length > 0 && (
                <rect
                  x={geometry.spineX - 4}
                  y={geometry.greenSpineTop}
                  width="8"
                  height={Math.max(24, geometry.greenSpineBottom - geometry.greenSpineTop)}
                  rx="4"
                  fill="#2DD4A8"
                  filter="url(#vtl-glow-green)"
                  className="vtl-flow-spine"
                />
              )}
              {outflows.length > 0 && (
                <rect
                  x={geometry.spineX - 4}
                  y={geometry.redSpineTop}
                  width="8"
                  height={Math.max(24, geometry.redSpineBottom - geometry.redSpineTop)}
                  rx="4"
                  fill="#FF5C6C"
                  filter="url(#vtl-glow-red)"
                  className="vtl-flow-spine"
                />
              )}

              {/* Right fan: green spine -> 8 inflow stock node dots */}
              {inflows.map((s, i) => {
                const dot = geometry.inflowDots[i];
                if (!dot || dot.x === 0) return null;
                const gSpan = Math.max(10, geometry.greenSpineBottom - geometry.greenSpineTop);
                const startY =
                  geometry.greenSpineTop +
                  8 +
                  ((i + 0.5) / Math.max(1, inflows.length)) * (gSpan - 16);
                const startX = geometry.spineX + 4;
                const cpX = startX + (dot.x - startX) * 0.5;
                const d = `M ${startX} ${startY} C ${cpX} ${startY}, ${cpX} ${dot.y}, ${dot.x} ${dot.y}`;
                const dimmed = focusSector !== null && focusSector !== s.sector;
                const dur = Math.max(0.65, Math.min(2.2, 1.4 / Math.max(0.5, s.relVol)));
                return (
                  <g
                    key={`fan-in-${s.symbol}`}
                    style={{ opacity: dimmed ? 0.08 : 0.95, transition: "opacity 180ms ease" }}
                  >
                    <path d={d} fill="none" stroke="rgba(45,212,168,0.24)" strokeWidth="1.4" />
                    <path
                      d={d}
                      fill="none"
                      stroke="#34D399"
                      strokeWidth="2.1"
                      className="vtl-flow-dotline"
                      style={{ ["--flow-dur" as string]: `${dur}s` }}
                    />
                  </g>
                );
              })}

              {/* Right fan: red spine -> 8 outflow stock node dots */}
              {outflows.map((s, i) => {
                const dot = geometry.outflowDots[i];
                if (!dot || dot.x === 0) return null;
                const rSpan = Math.max(10, geometry.redSpineBottom - geometry.redSpineTop);
                const startY =
                  geometry.redSpineTop +
                  8 +
                  ((i + 0.5) / Math.max(1, outflows.length)) * (rSpan - 16);
                const startX = geometry.spineX + 4;
                const cpX = startX + (dot.x - startX) * 0.5;
                const d = `M ${startX} ${startY} C ${cpX} ${startY}, ${cpX} ${dot.y}, ${dot.x} ${dot.y}`;
                const dimmed = focusSector !== null && focusSector !== s.sector;
                const dur = Math.max(0.65, Math.min(2.2, 1.4 / Math.max(0.5, s.relVol)));
                return (
                  <g
                    key={`fan-out-${s.symbol}`}
                    style={{ opacity: dimmed ? 0.08 : 0.95, transition: "opacity 180ms ease" }}
                  >
                    <path d={d} fill="none" stroke="rgba(255,92,108,0.22)" strokeWidth="1.4" />
                    <path
                      d={d}
                      fill="none"
                      stroke="#F87171"
                      strokeWidth="2.1"
                      className="vtl-flow-dotline"
                      style={{ ["--flow-dur" as string]: `${dur}s` }}
                    />
                  </g>
                );
              })}
            </svg>
          )}

          {/* Left column: 15 Sectors + dual green/red micro-bars + stacked ₹ values */}
          <div className="relative z-10 flex flex-col justify-between gap-1 py-1">
            {sectors.map((sec, i) => {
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
                  ref={(el) => {
                    sectorRowRefs.current[i] = el;
                  }}
                  type="button"
                  onMouseEnter={() => hoverCardsOn && setHoveredSector(sec.sector)}
                  onMouseLeave={() => setHoveredSector(null)}
                  className={cn(
                    "grid grid-cols-[minmax(0,1fr)_44px_48px] items-center gap-1.5 rounded-md px-1 py-0.5 text-left transition-opacity",
                    dimmed ? "opacity-25" : "opacity-100"
                  )}
                >
                  <div className="min-w-0 leading-tight">
                    <div className="truncate text-[11px] font-bold text-ink-primary">
                      {sec.sector}
                    </div>
                    <div
                      className={cn(
                        "font-mono text-[9.5px] font-semibold tabular-nums",
                        up ? "text-[#2DD4A8]" : "text-[#F87171]"
                      )}
                    >
                      {up ? "+" : "−"}
                      {Math.abs(sec.avgPct).toFixed(2)}%
                    </div>
                  </div>
                  <div className="space-y-1">
                    <div className="h-[4px] w-full overflow-hidden rounded-full bg-elevated/80">
                      <div
                        className="h-full rounded-full bg-[#2DD4A8] shadow-[0_0_6px_rgba(45,212,168,0.5)]"
                        style={{ width: `${greenW}%` }}
                      />
                    </div>
                    <div className="h-[4px] w-full overflow-hidden rounded-full bg-elevated/80">
                      <div
                        className="h-full rounded-full bg-[#FF5C6C] shadow-[0_0_6px_rgba(255,92,108,0.5)]"
                        style={{ width: `${redW}%` }}
                      />
                    </div>
                  </div>
                  <div className="text-right font-mono text-[9px] leading-tight tabular-nums">
                    <div className="whitespace-nowrap text-[#2DD4A8]">
                      {fmtCr(sec.inflowCr)}
                    </div>
                    <div className="whitespace-nowrap text-[#F87171]">
                      {fmtCr(sec.outflowCr)}
                    </div>
                  </div>
                </button>
              );
            })}
          </div>

          {/* Center column: spacer whose midpoint anchors the SVG vertical spines */}
          <div ref={spineColRef} className="hidden md:block" aria-hidden="true" />

          {/* Right column: Top 8 INFLOW & 8 OUTFLOW stocks with glowing node dots */}
          <div className="relative z-10 flex flex-col justify-between gap-4 py-1">
            {inflows.length > 0 && (
              <div className="flex flex-col">
                <div className="mb-1.5 flex items-baseline justify-between gap-2 pb-1">
                  <span className="inline-flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-ink-muted">
                    <span className="h-1.5 w-1.5 rounded-full bg-[#2DD4A8] vtl-pulse" />
                    Inflow est.
                  </span>
                  <span className="font-mono text-lg font-bold tracking-tight text-[#2DD4A8] tabular-nums">
                    {fmtCr(inflowTotal)}
                  </span>
                </div>
                <div className="space-y-0.5">
                  {inflows.map((s, i) => {
                    const dimmed = focusSector !== null && focusSector !== s.sector;
                    return (
                      <button
                        key={`in-${s.symbol}`}
                        type="button"
                        onMouseEnter={() => hoverCardsOn && setHoveredFlowStock(s)}
                        onMouseLeave={() => setHoveredFlowStock(null)}
                        onClick={() => onSelectSymbol?.(s.symbol, s.exchange, s.hit)}
                        className={cn(
                          "group flex w-full items-center justify-between gap-2 rounded-md px-1 py-[3px] text-left transition hover:bg-emerald-500/10",
                          dimmed ? "opacity-25" : "opacity-100"
                        )}
                      >
                        <span className="flex min-w-0 items-center gap-2">
                          <span
                            ref={(el) => {
                              inflowDotRefs.current[i] = el;
                            }}
                            className="h-2 w-2 shrink-0 rounded-full bg-[#2DD4A8] shadow-[0_0_8px_rgba(45,212,168,0.85)]"
                          />
                          <span className="truncate text-[12px] font-bold text-ink-primary group-hover:text-[#2DD4A8]">
                            {shortStockName(s.name, s.symbol)}
                          </span>
                        </span>
                        <span className="shrink-0 font-mono text-[11.5px] font-semibold text-[#2DD4A8] tabular-nums">
                          {fmtCr(s.turnoverCr)}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {outflows.length > 0 && (
              <div className="flex flex-col">
                <div className="mb-1.5 flex items-baseline justify-between gap-2 pb-1">
                  <span className="inline-flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-ink-muted">
                    <span className="h-1.5 w-1.5 rounded-full bg-[#FF5C6C]" />
                    Outflow est.
                  </span>
                  <span className="font-mono text-lg font-bold tracking-tight text-[#F87171] tabular-nums">
                    {fmtCr(outflowTotal)}
                  </span>
                </div>
                <div className="space-y-0.5">
                  {outflows.map((s, i) => {
                    const dimmed = focusSector !== null && focusSector !== s.sector;
                    return (
                      <button
                        key={`out-${s.symbol}`}
                        type="button"
                        onMouseEnter={() => hoverCardsOn && setHoveredFlowStock(s)}
                        onMouseLeave={() => setHoveredFlowStock(null)}
                        onClick={() => onSelectSymbol?.(s.symbol, s.exchange, s.hit)}
                        className={cn(
                          "group flex w-full items-center justify-between gap-2 rounded-md px-1 py-[3px] text-left transition hover:bg-rose-500/10",
                          dimmed ? "opacity-25" : "opacity-100"
                        )}
                      >
                        <span className="flex min-w-0 items-center gap-2">
                          <span
                            ref={(el) => {
                              outflowDotRefs.current[i] = el;
                            }}
                            className="h-2 w-2 shrink-0 rounded-full bg-[#FF5C6C] shadow-[0_0_8px_rgba(255,92,108,0.85)]"
                          />
                          <span className="truncate text-[12px] font-bold text-ink-primary group-hover:text-[#F87171]">
                            {shortStockName(s.name, s.symbol)}
                          </span>
                        </span>
                        <span className="shrink-0 font-mono text-[11.5px] font-semibold text-[#F87171] tabular-nums">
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

        {/* Left-panel hover tooltip card */}
        {hoverCardsOn && (hoveredFlowStock || hoveredSectorSummary) && (
          <div className="pointer-events-none absolute left-1/2 top-1/2 z-30 w-56 -translate-x-1/2 -translate-y-1/2 rounded-xl border border-subtle bg-surface/95 p-3.5 text-[11px] shadow-2xl backdrop-blur">
            {hoveredFlowStock ? (
              <>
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
                    <span className="font-mono font-bold text-ink-primary tabular-nums">
                      {formatINR(hoveredFlowStock.price)}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-ink-muted">Change</span>
                    <span
                      className={cn(
                        "font-mono font-bold tabular-nums",
                        hoveredFlowStock.changePct >= 0 ? "text-[#2DD4A8]" : "text-[#F87171]"
                      )}
                    >
                      {hoveredFlowStock.changePct >= 0 ? "+" : "−"}
                      {Math.abs(hoveredFlowStock.changePct).toFixed(2)}%
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-ink-muted">Turnover est.</span>
                    <span className="font-mono text-ink-primary tabular-nums">
                      {fmtCr(hoveredFlowStock.turnoverCr)}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-ink-muted">Volume</span>
                    <span className="font-mono text-ink-primary tabular-nums">
                      {hoveredFlowStock.relVol.toFixed(1)}× normal
                    </span>
                  </div>
                </div>
              </>
            ) : hoveredSectorSummary ? (
              <>
                <div className="mb-1.5 text-xs font-extrabold text-ink-primary">
                  {hoveredSectorSummary.sector}
                </div>
                <div className="space-y-1 text-[10.5px]">
                  <div className="flex justify-between">
                    <span className="text-ink-muted">Avg move</span>
                    <span
                      className={cn(
                        "font-mono font-bold tabular-nums",
                        hoveredSectorSummary.avgPct >= 0 ? "text-[#2DD4A8]" : "text-[#F87171]"
                      )}
                    >
                      {hoveredSectorSummary.avgPct >= 0 ? "+" : "−"}
                      {Math.abs(hoveredSectorSummary.avgPct).toFixed(2)}%
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-ink-muted">Inflow est.</span>
                    <span className="font-mono font-semibold text-[#2DD4A8] tabular-nums">
                      {fmtCr(hoveredSectorSummary.inflowCr)}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-ink-muted">Outflow est.</span>
                    <span className="font-mono font-semibold text-[#F87171] tabular-nums">
                      {fmtCr(hoveredSectorSummary.outflowCr)}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-ink-muted">Volume</span>
                    <span className="font-mono text-ink-primary tabular-nums">
                      {hoveredSectorSummary.relVol.toFixed(1)}× normal
                    </span>
                  </div>
                </div>
              </>
            ) : null}
          </div>
        )}
      </div>

      {/* ==================== RIGHT: FASTEST MOVERS BUBBLES ==================== */}
      <div className="ph-card relative flex h-full flex-col justify-between overflow-hidden p-5">
        <SnowflakeMark
          size={12}
          className="absolute right-[18%] top-[10%] text-indigo-300/25"
        />
        <SnowflakeMark
          size={14}
          className="absolute left-[14%] top-[48%] text-indigo-300/25"
        />

        {/* Header & controls */}
        <div className="relative z-10 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <h2 className="text-[1.55rem] font-bold leading-none tracking-tight text-ink-primary">
                Fastest{" "}
                <span className="font-serif text-[2rem] font-normal italic text-[#A5B4FC]">
                  movers
                </span>
              </h2>
              {fastestMoversTooltip}
            </div>
            <span className="rounded-full bg-[#23264A] px-2.5 py-1 text-[10.5px] font-medium text-[#A5B4FC]">
              {sessionLabel}
            </span>
          </div>
          <div className="flex flex-wrap items-center justify-end gap-1.5">
            <button
              type="button"
              onClick={() => setPaused((p) => !p)}
              className="inline-flex items-center gap-1.5 rounded-full border border-subtle bg-elevated px-3 py-1 text-[11px] font-semibold text-ink-primary transition hover:border-brand/50"
            >
              {paused ? (
                <Play className="h-3 w-3 text-[#2DD4A8]" />
              ) : (
                <Pause className="h-3 w-3 text-[#A5B4FC]" />
              )}
              {paused ? "Resume motion" : "Pause motion"}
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
                  ? "border-brand/45 bg-brand/10 text-[#6B8AFD]"
                  : "border-subtle bg-elevated text-ink-muted"
              )}
            >
              Hover cards: {hoverCardsOn ? "On" : "Off"}
            </button>
          </div>
        </div>

        {/* Fastest Inflows Floating Bubble Cluster */}
        <div className="relative z-10 mt-3">
          <div className="mb-1 flex items-center gap-1.5 text-xs font-medium text-[#2DD4A8]">
            <TrendingUp className="h-3.5 w-3.5" />
            Fastest Inflows
          </div>
          <div className="relative h-52 w-full">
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
                const bubSize =
                  s.bubbleSize !== undefined
                    ? Math.round(58 + s.bubbleSize * 40)
                    : slot.size;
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
                      width: `${bubSize}px`,
                      height: `${bubSize}px`,
                      transform: "translate(-50%, -50%)",
                    }}
                    className="absolute flex items-center justify-center focus:outline-none"
                  >
                    {slot.doubleHalo && (
                      <span
                        className="pointer-events-none absolute -inset-2 rounded-full border border-[#2DD4A8]/30"
                        aria-hidden="true"
                      />
                    )}
                    <span
                      className="vtl-halo-ring absolute inset-0 rounded-full border border-[#2DD4A8]/45"
                      style={{ ["--bob-delay" as string]: `${slot.delay}s` }}
                      aria-hidden="true"
                    />
                    <span
                      className="vtl-bubble-float relative flex h-full w-full flex-col items-center justify-center rounded-full border border-[#2DD4A8]/75 bg-[radial-gradient(circle_at_35%_30%,rgba(45,212,168,0.28),rgba(6,78,59,0.44))] px-1.5 text-center shadow-[0_0_24px_rgba(45,212,168,0.24)] backdrop-blur-[2px] transition hover:scale-105"
                      style={{
                        ["--bob-y" as string]: `${slot.bob}px`,
                        ["--bob-dur" as string]: `${slot.dur}s`,
                        ["--bob-delay" as string]: `${slot.delay}s`,
                      }}
                    >
                      <span className="max-w-full truncate text-[10.5px] font-extrabold text-ink-primary dark:text-white">
                        {shortStockName(s.name, s.symbol)}
                      </span>
                      <span className="font-mono text-[9.5px] font-bold text-emerald-700 dark:text-[#34D399] tabular-nums">
                        +{Math.abs(s.changePct).toFixed(2)}%
                      </span>
                    </span>
                  </button>
                );
              })
            )}
          </div>
        </div>

        {/* Fastest Outflows Floating Bubble Cluster */}
        <div className="relative z-10 mt-2">
          <div className="mb-1 flex items-center gap-1.5 text-xs font-medium text-[#F87171]">
            <TrendingDown className="h-3.5 w-3.5" />
            Fastest outflows
          </div>
          <div className="relative h-52 w-full">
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
                const bubSize =
                  s.bubbleSize !== undefined
                    ? Math.round(58 + s.bubbleSize * 40)
                    : slot.size;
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
                      width: `${bubSize}px`,
                      height: `${bubSize}px`,
                      transform: "translate(-50%, -50%)",
                    }}
                    className="absolute flex items-center justify-center focus:outline-none"
                  >
                    {slot.doubleHalo && (
                      <span
                        className="pointer-events-none absolute -inset-2 rounded-full border border-[#FF5C6C]/30"
                        aria-hidden="true"
                      />
                    )}
                    <span
                      className="vtl-halo-ring absolute inset-0 rounded-full border border-[#FF5C6C]/45"
                      style={{ ["--bob-delay" as string]: `${slot.delay}s` }}
                      aria-hidden="true"
                    />
                    <span
                      className="vtl-bubble-float relative flex h-full w-full flex-col items-center justify-center rounded-full border border-[#FF5C6C]/75 bg-[radial-gradient(circle_at_35%_30%,rgba(255,92,108,0.28),rgba(136,19,55,0.44))] px-1.5 text-center shadow-[0_0_24px_rgba(255,92,108,0.24)] backdrop-blur-[2px] transition hover:scale-105"
                      style={{
                        ["--bob-y" as string]: `${slot.bob}px`,
                        ["--bob-dur" as string]: `${slot.dur}s`,
                        ["--bob-delay" as string]: `${slot.delay}s`,
                      }}
                    >
                      <span className="max-w-full truncate text-[10.5px] font-extrabold text-ink-primary dark:text-white">
                        {shortStockName(s.name, s.symbol)}
                      </span>
                      <span className="font-mono text-[9.5px] font-bold text-rose-700 dark:text-[#F87171] tabular-nums">
                        −{Math.abs(s.changePct).toFixed(2)}%
                      </span>
                    </span>
                  </button>
                );
              })
            )}
          </div>
        </div>

        {/* Footer summary + collapsible "How to read this" */}
        <div className="relative z-10 mt-2 border-t border-subtle/60 pt-2.5 text-[11px] leading-relaxed text-ink-muted">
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
              )}{" "}
              · Size from {footerPhrase}&apos;s biggest net flows.
            </p>
          )}
          <button
            type="button"
            onClick={() => setHowToOpen((v) => !v)}
            className="mt-1.5 inline-flex items-center gap-1 font-semibold text-[#6B8AFD] hover:underline"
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
              turnover or 20D average traded value). Green curves and bubbles reflect
              positive price-change turnover; coral-red reflects negative price-change
              turnover. More parallel curves and larger bubbles indicate larger rupee
              flows; dot speed tracks relative volume vs normal.
            </p>
          )}
        </div>

        {/* Right-panel hover tooltip card */}
        {hoverCardsOn && hoveredBubbleStock && (
          <div className="pointer-events-none absolute left-1/2 top-1/2 z-30 w-52 -translate-x-1/2 -translate-y-1/2 rounded-xl border border-subtle bg-surface/95 p-3 text-[11px] shadow-2xl backdrop-blur">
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
                <span className="font-mono font-bold text-ink-primary tabular-nums">
                  {formatINR(hoveredBubbleStock.price)}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-ink-muted">Change</span>
                <span
                  className={cn(
                    "font-mono font-bold tabular-nums",
                    hoveredBubbleStock.changePct >= 0 ? "text-[#2DD4A8]" : "text-[#F87171]"
                  )}
                >
                  {hoveredBubbleStock.changePct >= 0 ? "+" : "−"}
                  {Math.abs(hoveredBubbleStock.changePct).toFixed(2)}%
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-ink-muted">Turnover est.</span>
                <span className="font-mono text-ink-primary tabular-nums">
                  {fmtCr(hoveredBubbleStock.turnoverCr)}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-ink-muted">Volume</span>
                <span className="font-mono text-ink-primary tabular-nums">
                  {hoveredBubbleStock.relVol.toFixed(1)}× normal
                </span>
              </div>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
