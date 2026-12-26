"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Loader2, Pause, Play, RefreshCw } from "lucide-react";
import { cn } from "@/lib/cn";
import { toNum } from "@/lib/format";
import type { MarketIndexSnapshot, QuoteSnapshot, Sp1ScreenerHit } from "@/types/api";

interface FollowTheMoneyProps {
  indices: MarketIndexSnapshot[];
  movers: QuoteSnapshot[];
  hits: Sp1ScreenerHit[];
  asOfSession?: string | null;
  loading?: boolean;
  onRetry?: () => void;
  onSelectSymbol?: (symbol: string, exchange: "NSE" | "BSE", hit?: Sp1ScreenerHit) => void;
}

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
  }, [movers, hits]);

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

  if (nodes.length === 0) {
    return (
      <section className="ph-card overflow-hidden p-5" aria-label="Follow the money animated flow graph">
        <div className="ph-kicker">MARKET → SECTORS → STOCKS</div>
        <h2 className="mt-0.5 text-2xl font-extrabold tracking-tight text-ink-primary">
          Follow the{" "}
          <span className="font-serif text-[2rem] font-normal italic text-brand">
            money.
          </span>
        </h2>
        <div className="vtl-blueprint-grid mt-4 flex min-h-[190px] flex-col items-center justify-center gap-2.5 rounded-2xl border border-subtle p-6 text-center text-xs text-ink-muted">
          {loading ? (
            <>
              <Loader2 className="h-5 w-5 animate-spin text-brand" />
              <span>Building NSE → Sectors → Leading Stocks particle graph…</span>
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
        "ph-card overflow-hidden p-5",
        paused && "vtl-motion-paused"
      )}
      aria-label="Follow the money animated flow graph"
    >
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="ph-kicker">MARKET → SECTORS → STOCKS</div>
          <h2 className="mt-0.5 text-2xl font-extrabold tracking-tight text-ink-primary">
            Follow the{" "}
            <span className="font-serif text-[2rem] font-normal italic text-brand">
              money.
            </span>
          </h2>
          <p className="mt-0.5 text-xs text-ink-muted">
            The {nodes.length} NSE sectors carrying the most momentum &amp; turnover, and the stock leading each
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-subtle bg-elevated px-2.5 py-1 font-mono text-[10px] font-bold text-ink-secondary">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 vtl-pulse" />
            {asOfSession ? `Session ${asOfSession}` : "Delayed/EOD"} · {totalStocks} stocks
          </span>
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

      {/* Blueprint Grid Flow Stage */}
      <div
        ref={stageRef}
        className="vtl-blueprint-grid relative mt-4 rounded-2xl border border-subtle p-4 lg:p-6"
      >
        {/* Full-stage SVG connecting exact right-center edge of NSE orb -> sectors -> leading stocks */}
        {geometry && geometry.rows.length === nodes.length && (
          <svg
            viewBox={`0 0 ${geometry.width} ${geometry.height}`}
            className="pointer-events-none absolute inset-0 z-0 hidden h-full w-full lg:block"
            aria-hidden="true"
          >
            {nodes.map((node, i) => {
              const row = geometry.rows[i];
              const green = node.isPositive;
              const stroke = green ? "#34d399" : "#fb7185";
              const strokeBg = green
                ? "rgba(16,185,129,0.22)"
                : "rgba(244,63,94,0.22)";
              const dur = Math.max(
                0.7,
                Math.min(2.4, 1.4 / Math.max(0.5, node.relVol))
              );
              const { originX, originY } = geometry;
              const dx = Math.max(0, row.sectorLeftX - originX);
              // Symmetrical cubic Bézier with horizontal tangents at both endpoints
              const cpX = originX + dx * 0.5;
              const dLeft = `M ${originX} ${originY} C ${cpX} ${originY}, ${cpX} ${row.sectorMidY}, ${row.sectorLeftX} ${row.sectorMidY}`;
              const dRight = `M ${row.sectorRightX} ${row.sectorMidY} L ${row.stockLeftX} ${row.stockMidY}`;

              return (
                <g key={`curve-${node.sector}`}>
                  <path
                    d={dLeft}
                    fill="none"
                    stroke={strokeBg}
                    strokeWidth="2.5"
                  />
                  <path
                    d={dLeft}
                    fill="none"
                    stroke={stroke}
                    strokeWidth="3"
                    className="vtl-flow-dotline"
                    style={{ ["--flow-dur" as string]: `${dur}s` }}
                  />
                  <path
                    d={dRight}
                    fill="none"
                    stroke={strokeBg}
                    strokeWidth="2.5"
                  />
                  <path
                    d={dRight}
                    fill="none"
                    stroke={stroke}
                    strokeWidth="3"
                    className="vtl-flow-dotline"
                    style={{ ["--flow-dur" as string]: `${dur}s` }}
                  />
                </g>
              );
            })}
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
