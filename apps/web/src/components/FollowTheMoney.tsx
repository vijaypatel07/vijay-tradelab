"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Calendar,
  CalendarDays,
  CalendarRange,
  Loader2,
  Pause,
  Play,
  RefreshCw,
} from "lucide-react";
import { HelpTipTrigger } from "@/components/HelpTip";
import { cn } from "@/lib/cn";
import { toNum } from "@/lib/format";
import type {
  FlowTimeframe,
  MarketFlowResponse,
  MarketIndexSnapshot,
  QuoteSnapshot,
  Sp1ScreenerHit,
} from "@/types/api";

interface FollowTheMoneyProps {
  indices: MarketIndexSnapshot[];
  movers: QuoteSnapshot[];
  hits: Sp1ScreenerHit[];
  asOfSession?: string | null;
  loading?: boolean;
  flowData?: MarketFlowResponse | null;
  flowLoading?: boolean;
  timeframe?: FlowTimeframe;
  onTimeframeChange?: (tf: FlowTimeframe) => void;
  onRetry?: () => void;
  onSelectSymbol?: (symbol: string, exchange: "NSE" | "BSE", hit?: Sp1ScreenerHit) => void;
}

const TIMEFRAME_OPTIONS: Array<{
  value: FlowTimeframe;
  label: string;
  Icon: React.ComponentType<{ className?: string }>;
}> = [
  { value: "daily", label: "Daily", Icon: Calendar },
  { value: "weekly", label: "Weekly", Icon: CalendarRange },
  { value: "monthly", label: "Monthly", Icon: CalendarDays },
];

interface SectorFlowNode {
  sector: string;
  avgPct: number;
  turnoverCr: number;
  relVol: number;
  upCount: number;
  downCount: number;
  stockCount: number;
  isPositive: boolean;
  leader: {
    symbol: string;
    name: string;
    exchange: "NSE" | "BSE";
    pct: number;
    turnoverCr: number;
    hit?: Sp1ScreenerHit;
  };
}

function fmtCr(v: number): string {
  if (!Number.isFinite(v) || v <= 0) return "₹0 cr";
  if (v >= 100) return `₹${Math.round(v).toLocaleString("en-IN")} cr`;
  return `₹${v.toFixed(1)} cr`;
}

export function FollowTheMoney({
  movers,
  hits,
  asOfSession,
  loading = false,
  flowData = null,
  flowLoading = false,
  timeframe = "daily",
  onTimeframeChange,
  onRetry,
  onSelectSymbol,
}: FollowTheMoneyProps) {
  const [paused, setPaused] = useState(false);
  const [hoverCardsOn, setHoverCardsOn] = useState(true);
  const [hoveredSector, setHoveredSector] = useState<SectorFlowNode | null>(null);

  const stageRef = useRef<HTMLDivElement | null>(null);
  const orbRef = useRef<HTMLDivElement | null>(null);
  const sectorRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const stockRefs = useRef<Array<HTMLButtonElement | null>>([]);

  const [geometry, setGeometry] = useState<{
    width: number;
    height: number;
    originX: number;
    originY: number;
    rows: Array<{
      sectorLeftX: number;
      sectorRightX: number;
      sectorMidY: number;
      stockLeftX: number;
      stockMidY: number;
    }>;
  } | null>(null);

  const { nodes, totalStocks, upTotal, downTotal } = useMemo(() => {
    if (flowData && flowData.status === "OK" && flowData.sectors.length > 0) {
      const mapped: SectorFlowNode[] = flowData.sectors.map((s) => ({
        sector: s.sector,
        avgPct: s.avg_pct,
        turnoverCr: s.total_cr,
        relVol: s.rel_volume || 1,
        upCount: s.up_count,
        downCount: s.down_count,
        stockCount: s.stock_count,
        isPositive: s.avg_pct >= 0,
        leader: {
          symbol: s.leader_symbol,
          name: s.leader_name || s.leader_symbol,
          exchange: "NSE",
          pct: s.leader_pct,
          turnoverCr: s.leader_turnover_cr,
          hit: hits.find((h) => h.symbol === s.leader_symbol),
        },
      }));
      const pos = mapped.filter((s) => s.isPositive).slice(0, 3);
      const neg = mapped.filter((s) => !s.isPositive).slice(0, 3);
      const combined = [...pos, ...neg];
      if (combined.length < 6) {
        for (const r of mapped) {
          if (combined.length >= 6) break;
          if (!combined.some((c) => c.sector === r.sector)) combined.push(r);
        }
      }
      return {
        nodes: combined.slice(0, 6),
        totalStocks: flowData.total_stocks,
        upTotal: flowData.up_count,
        downTotal: flowData.down_count,
      };
    }

    if (flowData && flowData.status === "INSUFFICIENT_HISTORY") {
      return { nodes: [], totalStocks: 0, upTotal: 0, downTotal: 0 };
    }

    const seen = new Set<string>();
    const map = new Map<
      string,
      Array<{
        symbol: string;
        name: string;
        exchange: "NSE" | "BSE";
        pct: number;
        turnoverCr: number;
        relVol: number;
        hit?: Sp1ScreenerHit;
      }>
    >();

    let up = 0;
    let down = 0;

    for (const m of movers) {
      const hit = hits.find((h) => h.symbol === m.symbol);
      const sec = m.sector?.trim() || hit?.industry?.trim() || "Large Cap";
      const pct = toNum(m.change_pct);
      const tCr =
        hit?.avg_turnover_20d_cr ??
        (toNum(m.last_price) > 0 && (m.volume ?? 0) > 0
          ? (toNum(m.last_price) * Number(m.volume)) / 1e7
          : 1);
      if (pct >= 0) up += 1;
      else down += 1;
      const arr = map.get(sec) ?? [];
      arr.push({
        symbol: m.symbol,
        name: m.company_name || m.symbol,
        exchange: m.exchange,
        pct,
        turnoverCr: tCr,
        relVol: hit?.rel_volume ?? 1,
        hit,
      });
      map.set(sec, arr);
      seen.add(m.symbol);
    }

    for (const h of hits) {
      if (seen.has(h.symbol)) continue;
      const sec = h.industry?.trim() || "Other";
      const pct = h.return_20d_pct ? h.return_20d_pct / 20 : 0.35;
      if (pct >= 0) up += 1;
      else down += 1;
      const arr = map.get(sec) ?? [];
      arr.push({
        symbol: h.symbol,
        name: h.company_name || h.symbol,
        exchange: h.exchange,
        pct,
        turnoverCr: h.avg_turnover_20d_cr ?? 1,
        relVol: h.rel_volume ?? 1,
        hit: h,
      });
      map.set(sec, arr);
    }

    const built: SectorFlowNode[] = Array.from(map.entries()).map(([sector, list]) => {
      const sorted = [...list].sort((a, b) => b.turnoverCr - a.turnoverCr);
      const avgPct = list.reduce((acc, s) => acc + s.pct, 0) / Math.max(1, list.length);
      const avgRelVol = list.reduce((acc, s) => acc + s.relVol, 0) / Math.max(1, list.length);
      return {
        sector,
        avgPct,
        turnoverCr: list.reduce((acc, s) => acc + s.turnoverCr, 0),
        relVol: avgRelVol,
        upCount: list.filter((s) => s.pct >= 0).length,
        downCount: list.filter((s) => s.pct < 0).length,
        stockCount: list.length,
        isPositive: avgPct >= 0,
        leader: sorted[0],
      };
    });

    const positives = built
      .filter((s) => s.isPositive)
      .sort((a, b) => b.turnoverCr - a.turnoverCr)
      .slice(0, 3);
    const negatives = built
      .filter((s) => !s.isPositive)
      .sort((a, b) => b.turnoverCr - a.turnoverCr)
      .slice(0, 3);

    // Ensure up to 6 rows even in a strongly one-sided market
    const combined = [...positives, ...negatives];
    if (combined.length < 6) {
      const rest = built
        .filter((s) => !combined.some((c) => c.sector === s.sector))
        .sort((a, b) => b.turnoverCr - a.turnoverCr);
      for (const r of rest) {
        if (combined.length >= 6) break;
        combined.push(r);
      }
    }

    return {
      nodes: combined.slice(0, 6),
      totalStocks: up + down,
      upTotal: up,
      downTotal: down,
    };
  }, [flowData, movers, hits]);

  const measureGeometry = useCallback(() => {
    const stage = stageRef.current;
    const orb = orbRef.current;
    if (!stage || !orb || nodes.length === 0) {
      setGeometry(null);
      return;
    }

    const stageRect = stage.getBoundingClientRect();
    if (stageRect.width === 0 || stageRect.height === 0) return;

    const orbRect = orb.getBoundingClientRect();
    // Exact right-center edge of the NSE circle in stage coordinates
    const originX = orbRect.right - stageRect.left;
    const originY = orbRect.top + orbRect.height / 2 - stageRect.top;

    const rows = nodes.map((_, i) => {
      const secEl = sectorRefs.current[i];
      const stkEl = stockRefs.current[i];
      if (!secEl || !stkEl) return null;
      const secRect = secEl.getBoundingClientRect();
      const stkRect = stkEl.getBoundingClientRect();
      return {
        sectorLeftX: secRect.left - stageRect.left,
        sectorRightX: secRect.right - stageRect.left,
        sectorMidY: secRect.top + secRect.height / 2 - stageRect.top,
        stockLeftX: stkRect.left - stageRect.left,
        stockMidY: stkRect.top + stkRect.height / 2 - stageRect.top,
      };
    });

    if (rows.some((r) => r === null)) return;

    setGeometry({
      width: stageRect.width,
      height: stageRect.height,
      originX,
      originY,
      rows: rows as Array<{
        sectorLeftX: number;
        sectorRightX: number;
        sectorMidY: number;
        stockLeftX: number;
        stockMidY: number;
      }>,
    });
  }, [nodes]);

  useEffect(() => {
    if (nodes.length === 0) return;
    const raf = window.requestAnimationFrame(() => {
      measureGeometry();
    });

    const stage = stageRef.current;
    let ro: ResizeObserver | null = null;
    if (stage && typeof ResizeObserver !== "undefined") {
      ro = new ResizeObserver(() => measureGeometry());
      ro.observe(stage);
      if (orbRef.current) ro.observe(orbRef.current);
      sectorRefs.current.forEach((el) => el && ro?.observe(el));
      stockRefs.current.forEach((el) => el && ro?.observe(el));
    }
    window.addEventListener("resize", measureGeometry);

    return () => {
      window.cancelAnimationFrame(raf);
      ro?.disconnect();
      window.removeEventListener("resize", measureGeometry);
    };
  }, [nodes, measureGeometry]);

  const periodPillLabel =
    flowData?.period_label ||
    (asOfSession ? `Session ${asOfSession}` : "Delayed/EOD");

  const timeframeControl = onTimeframeChange ? (
    <div
      role="group"
      aria-label="Flow timeframe"
      className="inline-flex shrink-0 items-center gap-0.5 rounded-full border border-subtle bg-elevated p-0.5"
    >
      {TIMEFRAME_OPTIONS.map(({ value, label, Icon }) => {
        const active = timeframe === value;
        return (
          <button
            key={value}
            type="button"
            aria-pressed={active}
            onClick={() => onTimeframeChange(value)}
            className={cn(
              "inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-1 text-[11px] font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand",
              active
                ? "bg-[#4F46E5] text-white shadow-sm"
                : "text-ink-muted hover:text-ink-primary"
            )}
          >
            <Icon className="h-3 w-3 shrink-0" aria-hidden="true" />
            {label}
          </button>
        );
      })}
    </div>
  ) : null;

  const followTitle = (
    <div className="flex items-center gap-2">
      <h2 className="mt-0.5 text-2xl font-extrabold tracking-tight text-ink-primary">
        Follow the{" "}
        <span className="font-serif text-[2rem] font-normal italic text-brand">
          money.
        </span>
      </h2>
      <HelpTipTrigger
        title="Follow the money"
        body="Track where big money is moving across sectors and stocks for the selected period (daily / weekly / monthly)."
        ariaLabel="About Follow the money"
      />
    </div>
  );

  if (nodes.length === 0) {
    const insufficient = flowData?.status === "INSUFFICIENT_HISTORY";
    return (
      <section className="ph-card overflow-hidden p-5" aria-label="Follow the money animated flow graph">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="ph-kicker">MARKET → SECTORS → STOCKS</div>
            {followTitle}
          </div>
          {timeframeControl}
        </div>
        <div className="vtl-blueprint-grid mt-4 flex min-h-[190px] flex-col items-center justify-center gap-2.5 rounded-2xl border border-subtle p-6 text-center text-xs text-ink-muted">
          {loading || flowLoading ? (
            <>
              <Loader2 className="h-5 w-5 animate-spin text-brand" />
              <span>Building NSE → Sectors → Leading Stocks flow graph…</span>
            </>
          ) : insufficient && flowData ? (
            <>
              <span className="font-semibold text-ink-secondary">
                Collecting history: {flowData.sessions_available}/{flowData.sessions_required} sessions
              </span>
              <span className="max-w-md text-[11px] text-ink-muted">
                {timeframe === "weekly" ? "Weekly" : "Monthly"} flow requires{" "}
                {flowData.sessions_required} completed trading sessions. No values are fabricated.
              </span>
            </>
          ) : (
            <>
              <span>Sector flow data is temporarily unavailable.</span>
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
      </section>
    );
  }

  return (
    <section
      className={cn(
        "ph-card relative overflow-hidden p-5",
        paused && "vtl-motion-paused"
      )}
      aria-label="Follow the money animated flow graph"
    >
      {/* Header */}
      <div className="flex flex-col gap-3 xl:flex-row xl:items-start xl:justify-between">
        <div className="min-w-0">
          <div className="ph-kicker">MARKET → SECTORS → STOCKS</div>
          {followTitle}
          <p className="mt-0.5 text-xs text-ink-muted">
            The {nodes.length} NSE sectors carrying the most momentum &amp; turnover, and the stock leading each
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 xl:shrink-0 xl:flex-nowrap xl:justify-end">
          {timeframeControl}
          <span className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border border-subtle bg-elevated px-2.5 py-1 font-mono text-[10px] font-bold text-ink-secondary">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 vtl-pulse" />
            {periodPillLabel} · {totalStocks} stocks
          </span>
          <button
            type="button"
            onClick={() => setPaused((p) => !p)}
            className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border border-subtle bg-elevated px-2.5 py-1 text-[11px] font-semibold text-ink-primary transition hover:border-brand/50"
          >
            {paused ? <Play className="h-3 w-3 text-bull" /> : <Pause className="h-3 w-3 text-brand" />}
            {paused ? "Play motion" : "Pause motion"}
          </button>
          <button
            type="button"
            onClick={() => setHoverCardsOn((h) => !h)}
            className={cn(
              "shrink-0 whitespace-nowrap rounded-full border px-2.5 py-1 text-[11px] font-semibold transition",
              hoverCardsOn
                ? "border-brand/40 bg-brand/10 text-brand"
                : "border-subtle bg-elevated text-ink-muted"
            )}
          >
            Hover cards: {hoverCardsOn ? "On" : "Off"}
          </button>
        </div>
      </div>

      {/* Blueprint Grid Flow Stage */}
      <div
        ref={stageRef}
        className="vtl-blueprint-grid relative mt-4 rounded-2xl border border-subtle p-4 lg:p-6"
      >
        {/* Full-stage theme-aware Sankey gradient ribbons connecting exact right-center edge of NSE orb -> sectors -> leading stocks */}
        {geometry && geometry.rows.length === nodes.length && (
          <svg
            viewBox={`0 0 ${geometry.width} ${geometry.height}`}
            className="pointer-events-none absolute inset-0 z-0 hidden h-full w-full lg:block"
            aria-hidden="true"
          >
            <defs>
              <linearGradient
                id="vtl-sankey-bull-left"
                x1="0%"
                y1="0%"
                x2="100%"
                y2="0%"
              >
                <stop offset="0%" stopColor="var(--accent-brand)" stopOpacity="0.34" />
                <stop offset="100%" stopColor="var(--accent-bull)" stopOpacity="0.46" />
              </linearGradient>
              <linearGradient
                id="vtl-sankey-bear-left"
                x1="0%"
                y1="0%"
                x2="100%"
                y2="0%"
              >
                <stop offset="0%" stopColor="var(--accent-brand)" stopOpacity="0.34" />
                <stop offset="100%" stopColor="var(--accent-bear)" stopOpacity="0.46" />
              </linearGradient>
              <linearGradient
                id="vtl-sankey-bull-right"
                x1="0%"
                y1="0%"
                x2="100%"
                y2="0%"
              >
                <stop offset="0%" stopColor="var(--accent-bull)" stopOpacity="0.42" />
                <stop offset="100%" stopColor="var(--accent-bull)" stopOpacity="0.22" />
              </linearGradient>
              <linearGradient
                id="vtl-sankey-bear-right"
                x1="0%"
                y1="0%"
                x2="100%"
                y2="0%"
              >
                <stop offset="0%" stopColor="var(--accent-bear)" stopOpacity="0.42" />
                <stop offset="100%" stopColor="var(--accent-bear)" stopOpacity="0.22" />
              </linearGradient>
            </defs>

            {(() => {
              const maxTurnover = Math.max(
                1,
                ...nodes.map((n) => n.turnoverCr || 0)
              );
              const { originX, originY } = geometry;
              const startX = originX - 2; // slightly tucked inside circle border so zero visual gap

              return (
                <>
                  {nodes.map((node, i) => {
                    const row = geometry.rows[i];
                    const green = node.isPositive;
                    const accentVar = green
                      ? "var(--accent-bull)"
                      : "var(--accent-bear)";
                    const fillLeft = green
                      ? "url(#vtl-sankey-bull-left)"
                      : "url(#vtl-sankey-bear-left)";
                    const fillRight = green
                      ? "url(#vtl-sankey-bull-right)"
                      : "url(#vtl-sankey-bear-right)";
                    const dur = Math.max(
                      0.7,
                      Math.min(2.4, 1.4 / Math.max(0.5, node.relVol))
                    );

                    const ratio = Math.max(
                      0.25,
                      Math.min(1, (node.turnoverCr || 0) / maxTurnover)
                    );
                    const ribbonH = Math.round(10 + ratio * 16); // 10px–26px at sector edge
                    const halfEnd = ribbonH / 2;
                    const halfStart = Math.max(4, ribbonH * 0.34);

                    const endX = row.sectorLeftX + 1; // flush with card border
                    const dx = Math.max(0, endX - startX);
                    const cpX = startX + dx * 0.5;

                    // Filled symmetrical Sankey ribbon (NSE circle -> sector card)
                    const ribbonLeft = [
                      `M ${startX} ${originY - halfStart}`,
                      `C ${cpX} ${originY - halfStart}, ${cpX} ${row.sectorMidY - halfEnd}, ${endX} ${row.sectorMidY - halfEnd}`,
                      `L ${endX} ${row.sectorMidY + halfEnd}`,
                      `C ${cpX} ${row.sectorMidY + halfEnd}, ${cpX} ${originY + halfStart}, ${startX} ${originY + halfStart}`,
                      "Z",
                    ].join(" ");

                    // Centerline animated flow path (NSE circle -> sector card)
                    const dLeft = `M ${startX} ${originY} C ${cpX} ${originY}, ${cpX} ${row.sectorMidY}, ${endX} ${row.sectorMidY}`;

                    // Filled bridge ribbon + centerline (sector card -> leading stock card)
                    const rStartX = row.sectorRightX - 1;
                    const rEndX = row.stockLeftX + 1;
                    const rDx = Math.max(0, rEndX - rStartX);
                    const rCpX = rStartX + rDx * 0.5;
                    const halfBridge = Math.max(5, halfEnd * 0.85);
                    const ribbonRight = [
                      `M ${rStartX} ${row.sectorMidY - halfBridge}`,
                      `C ${rCpX} ${row.sectorMidY - halfBridge}, ${rCpX} ${row.stockMidY - halfBridge}, ${rEndX} ${row.stockMidY - halfBridge}`,
                      `L ${rEndX} ${row.stockMidY + halfBridge}`,
                      `C ${rCpX} ${row.stockMidY + halfBridge}, ${rCpX} ${row.sectorMidY + halfBridge}, ${rStartX} ${row.sectorMidY + halfBridge}`,
                      "Z",
                    ].join(" ");
                    const dRight = `M ${rStartX} ${row.sectorMidY} C ${rCpX} ${row.sectorMidY}, ${rCpX} ${row.stockMidY}, ${rEndX} ${row.stockMidY}`;

                    const isDimmed =
                      hoveredSector !== null &&
                      hoveredSector.sector !== node.sector;
                    const isActive = hoveredSector?.sector === node.sector;

                    return (
                      <g
                        key={`curve-${node.sector}`}
                        style={{
                          opacity: isDimmed ? 0.25 : 1,
                          transition: "opacity 180ms ease",
                        }}
                      >
                        <path
                          d={ribbonLeft}
                          fill={fillLeft}
                          style={{
                            opacity: isActive ? 1 : 0.78,
                            transition: "opacity 180ms ease",
                          }}
                        />
                        <path
                          d={dLeft}
                          fill="none"
                          stroke={accentVar}
                          strokeWidth={isActive ? "2.6" : "2"}
                          strokeOpacity={isActive ? 0.95 : 0.65}
                          className="vtl-flow-dotline"
                          style={{ ["--flow-dur" as string]: `${dur}s` }}
                        />
                        <path
                          d={ribbonRight}
                          fill={fillRight}
                          style={{
                            opacity: isActive ? 1 : 0.8,
                            transition: "opacity 180ms ease",
                          }}
                        />
                        <path
                          d={dRight}
                          fill="none"
                          stroke={accentVar}
                          strokeWidth={isActive ? "2.6" : "2"}
                          strokeOpacity={isActive ? 0.95 : 0.65}
                          className="vtl-flow-dotline"
                          style={{ ["--flow-dur" as string]: `${dur}s` }}
                        />
                      </g>
                    );
                  })}

                  {/* Common origin anchor dot physically attached to NSE circle's right-center edge */}
                  <circle
                    cx={originX}
                    cy={originY}
                    r="5.5"
                    fill="var(--bg-surface)"
                    stroke="var(--accent-brand)"
                    strokeWidth="2.5"
                  />
                </>
              );
            })()}
          </svg>
        )}

        <div className="relative z-10 grid items-center gap-4 lg:grid-cols-[190px_1fr] lg:gap-16">
          {/* LEFT: Concentric NSE MARKET Orb */}
          <div className="flex flex-col items-center justify-center py-4">
            <div
              ref={orbRef}
              className="vtl-market-orb relative flex h-40 w-40 items-center justify-center rounded-full border border-brand/40 bg-gradient-to-br from-brand/15 via-surface to-emerald-500/10"
            >
              <div className="absolute inset-2.5 rounded-full border border-subtle/80" />
              <div className="text-center">
                <div className="text-2xl font-extrabold tracking-tight text-ink-primary">
                  NSE
                </div>
                <div className="font-mono text-[10px] font-bold tracking-[0.2em] text-ink-muted">
                  MARKET
                </div>
                <div className="mt-1 font-mono text-[10px] text-ink-secondary">
                  {totalStocks} equity stocks
                </div>
              </div>
            </div>
            <div className="mt-3 space-y-0.5 text-center font-mono text-[11px] font-bold">
              <div className="text-bull">▲ {upTotal} advancing</div>
              <div className="text-bear">▼ {downTotal} declining</div>
            </div>
          </div>

          {/* RIGHT: 6 Sector Cards + 6 Leading Stock Cards */}
          <div className="relative">
            {/* Aligned Sector & Stock rows */}
            <div className="relative z-10 space-y-2.5">
              {nodes.map((node, i) => {
                const green = node.isPositive;
                const barPct = Math.max(12, Math.min(100, Math.abs(node.leader.pct) * 18 + 22));
                const isHovered = hoveredSector?.sector === node.sector;
                return (
                  <div
                    key={node.sector}
                    className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-[1fr_72px_1fr] lg:items-center"
                  >
                    {/* Sector Card */}
                    <button
                      ref={(el) => {
                        sectorRefs.current[i] = el;
                      }}
                      type="button"
                      onMouseEnter={() => hoverCardsOn && setHoveredSector(node)}
                      onMouseLeave={() => setHoveredSector(null)}
                      onClick={() =>
                        onSelectSymbol?.(
                          node.leader.symbol,
                          node.leader.exchange,
                          node.leader.hit
                        )
                      }
                      className={cn(
                        "rounded-xl border bg-surface/95 px-3.5 py-2.5 text-left transition",
                        green
                          ? "border-emerald-500/45 hover:border-emerald-400"
                          : "border-rose-500/45 hover:border-rose-400",
                        isHovered && "ring-2 ring-brand/40"
                      )}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-xs font-extrabold text-ink-primary">
                          {node.sector}
                        </span>
                        <span
                          className={cn(
                            "shrink-0 font-mono text-xs font-bold",
                            green ? "text-bull" : "text-bear"
                          )}
                        >
                          {green ? "+" : "−"}
                          {Math.abs(node.avgPct).toFixed(2)}%
                        </span>
                      </div>
                      <div className="mt-0.5 truncate text-[10px] text-ink-muted">
                        {node.stockCount} {node.stockCount === 1 ? "stock" : "stocks"} ·{" "}
                        <span className={green ? "text-bull" : "text-bear"}>
                          {green ? "Inflow est." : "Outflow est."} {fmtCr(node.turnoverCr)}
                        </span>
                      </div>
                    </button>

                    {/* Spacer for SVG bridge on desktop */}
                    <div className="hidden lg:block" />

                    {/* Leading Stock Card */}
                    <button
                      ref={(el) => {
                        stockRefs.current[i] = el;
                      }}
                      type="button"
                      onClick={() =>
                        onSelectSymbol?.(
                          node.leader.symbol,
                          node.leader.exchange,
                          node.leader.hit
                        )
                      }
                      className={cn(
                        "overflow-hidden rounded-xl border bg-surface/95 px-3.5 py-2.5 text-left transition hover:-translate-y-0.5 hover:shadow-md",
                        green
                          ? "border-emerald-500/40 hover:border-emerald-400"
                          : "border-rose-500/40 hover:border-rose-400"
                      )}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-xs font-extrabold text-ink-primary">
                          {node.leader.name}
                        </span>
                        <span
                          className={cn(
                            "shrink-0 font-mono text-xs font-bold",
                            node.leader.pct >= 0 ? "text-bull" : "text-bear"
                          )}
                        >
                          {node.leader.pct >= 0 ? "+" : "−"}
                          {Math.abs(node.leader.pct).toFixed(2)}%
                        </span>
                      </div>
                      <div className="mt-0.5 truncate text-[10px] text-ink-muted">
                        {node.sector} · est. {fmtCr(node.leader.turnoverCr)}
                      </div>
                      <div className="mt-1.5 h-1 w-full overflow-hidden rounded-full bg-elevated">
                        <div
                          className={cn(
                            "h-full rounded-full",
                            green ? "bg-emerald-500" : "bg-rose-500"
                          )}
                          style={{ width: `${barPct}%` }}
                        />
                      </div>
                    </button>
                  </div>
                );
              })}
            </div>

            {/* Interactive Hover Tooltip Card (just like the reference screenshot) */}
            {hoverCardsOn && hoveredSector && (
              <div className="pointer-events-none absolute left-1/2 top-4 z-30 hidden w-56 -translate-x-1/2 rounded-xl border border-subtle bg-surface/95 p-3.5 text-[11px] shadow-2xl backdrop-blur lg:block">
                <div className="mb-2 text-xs font-extrabold text-ink-primary">
                  {hoveredSector.sector}
                </div>
                <div className="space-y-1 text-[10.5px]">
                  <div className="flex justify-between">
                    <span className="text-ink-muted">Flow est.</span>
                    <span
                      className={cn(
                        "font-mono font-bold",
                        hoveredSector.isPositive ? "text-bull" : "text-bear"
                      )}
                    >
                      {hoveredSector.isPositive ? "+" : "−"}
                      {fmtCr(hoveredSector.turnoverCr)}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-ink-muted">Price change</span>
                    <span
                      className={cn(
                        "font-mono font-bold",
                        hoveredSector.avgPct >= 0 ? "text-bull" : "text-bear"
                      )}
                    >
                      {hoveredSector.avgPct >= 0 ? "+" : "−"}
                      {Math.abs(hoveredSector.avgPct).toFixed(2)}%
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-ink-muted">Speed</span>
                    <span className="font-mono text-ink-primary">
                      {hoveredSector.relVol.toFixed(1)}× normal
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-ink-muted">Breadth</span>
                    <span className="font-mono">
                      <span className="text-bull">{hoveredSector.upCount} up</span> ·{" "}
                      <span className="text-bear">{hoveredSector.downCount} down</span>
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-ink-muted">Stocks</span>
                    <span className="font-mono text-ink-primary">
                      {hoveredSector.stockCount}
                    </span>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>

      <p className="mt-2.5 text-[10px] text-ink-muted">
        Stocks only (no F&amp;O). Estimated turnover figures are computed from NSE delayed quote volume × price or 20-day average traded value.
      </p>
    </section>
  );
}
