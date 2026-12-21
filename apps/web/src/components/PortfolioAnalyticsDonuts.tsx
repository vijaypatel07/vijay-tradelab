"use client";

import React, { useMemo, useState } from "react";
import { cn } from "@/lib/cn";
import { formatINR, toNum } from "@/lib/format";
import type { PositionView } from "@/types/api";

const PALETTE = [
  "#2563eb", // blue
  "#38bdf8", // sky
  "#10b981", // emerald
  "#f59e0b", // amber
  "#8b5cf6", // violet
  "#ec4899", // pink
  "#14b8a6", // teal
  "#f97316", // orange
  "#6366f1", // indigo
  "#84cc16", // lime
  "#e11d48", // rose
  "#94a3b8", // slate
];

interface Slice {
  label: string;
  value: number;
  pct: number;
  color: string;
}

function DonutChart({
  centerLabel,
  slices,
}: {
  centerLabel: string;
  slices: Slice[];
}) {
  const [hovered, setHovered] = useState<string | null>(null);
  const size = 160;
  const strokeWidth = 24;
  const radius = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;

  let cumulativePct = 0;
  const activeSlice = slices.find((s) => s.label === hovered) ?? null;

  return (
    <div className="flex flex-col items-center gap-4 sm:flex-row sm:items-center sm:gap-6">
      <div className="relative h-40 w-40 shrink-0">
        <svg
          viewBox={`0 0 ${size} ${size}`}
          className="h-full w-full -rotate-90"
          role="img"
          aria-label={`${centerLabel} allocation donut chart`}
        >
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke="currentColor"
            strokeWidth={strokeWidth}
            className="text-elevated"
          />
          {slices.map((slice) => {
            const dash = (slice.pct / 100) * circumference;
            const offset = -((cumulativePct / 100) * circumference);
            cumulativePct += slice.pct;
            const isActive = hovered === slice.label;
            return (
              <circle
                key={slice.label}
                cx={size / 2}
                cy={size / 2}
                r={radius}
                fill="none"
                stroke={slice.color}
                strokeWidth={isActive ? strokeWidth + 4 : strokeWidth}
                strokeDasharray={`${Math.max(0, dash)} ${circumference}`}
                strokeDashoffset={offset}
                onMouseEnter={() => setHovered(slice.label)}
                onMouseLeave={() => setHovered(null)}
                className="cursor-pointer transition-all duration-150"
              />
            );
          })}
        </svg>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center px-3 text-center">
          <span className="max-w-full truncate text-[11px] font-medium text-ink-muted">
            {activeSlice ? activeSlice.label : centerLabel}
          </span>
          {activeSlice && (
            <span className="num-mono text-xs font-bold text-ink-primary">
              {activeSlice.pct.toFixed(1)}%
            </span>
          )}
        </div>
      </div>

      <div className="w-full max-w-xs flex-1 space-y-1.5 max-h-44 overflow-y-auto pr-1">
        {slices.map((slice) => (
          <div
            key={slice.label}
            onMouseEnter={() => setHovered(slice.label)}
            onMouseLeave={() => setHovered(null)}
            className={cn(
              "flex items-center justify-between gap-3 rounded px-1.5 py-0.5 text-xs transition",
              hovered === slice.label ? "bg-elevated" : "hover:bg-elevated/60"
            )}
          >
            <span className="flex min-w-0 items-center gap-2">
              <span
                className="h-2.5 w-2.5 shrink-0 rounded-full"
                style={{ backgroundColor: slice.color }}
              />
              <span className="truncate font-medium text-ink-primary">
                {slice.label}
              </span>
            </span>
            <span className="num-mono shrink-0 text-[11px] text-ink-secondary">
              {slice.pct.toFixed(2)}%
              <span className="ml-1.5 text-[10px] text-ink-muted">
                ({formatINR(slice.value)})
              </span>
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

interface PortfolioAnalyticsDonutsProps {
  positions: PositionView[];
}

export function PortfolioAnalyticsDonuts({
  positions,
}: PortfolioAnalyticsDonutsProps) {
  const [basis, setBasis] = useState<"current" | "invested">("current");

  const { stockSlices, sectorSlices } = useMemo(() => {
    const getVal = (p: PositionView) =>
      basis === "current"
        ? Math.max(0, toNum(p.market_value))
        : Math.max(0, toNum(p.avg_entry_price) * toNum(p.quantity));

    const total = positions.reduce((acc, p) => acc + getVal(p), 0);

    const stSlices: Slice[] = [...positions]
      .map((p) => ({ label: p.symbol, value: getVal(p) }))
      .filter((x) => x.value > 0)
      .sort((a, b) => b.value - a.value)
      .map((item, idx) => ({
        label: item.label,
        value: item.value,
        pct: total > 0 ? (item.value / total) * 100 : 0,
        color: PALETTE[idx % PALETTE.length],
      }));

    const secMap = new Map<string, number>();
    for (const p of positions) {
      const sec = p.sector || "Other";
      secMap.set(sec, (secMap.get(sec) ?? 0) + getVal(p));
    }
    const seSlices: Slice[] = Array.from(secMap.entries())
      .map(([label, value]) => ({ label, value }))
      .filter((x) => x.value > 0)
      .sort((a, b) => b.value - a.value)
      .map((item, idx) => ({
        label: item.label,
        value: item.value,
        pct: total > 0 ? (item.value / total) * 100 : 0,
        color: PALETTE[idx % PALETTE.length],
      }));

    return { stockSlices: stSlices, sectorSlices: seSlices };
  }, [positions, basis]);

  if (positions.length === 0) return null;

  return (
    <div className="panel p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-subtle pb-2.5">
        <h2 className="text-sm font-bold text-ink-primary">Portfolio analytics</h2>
        <div className="flex items-center gap-4 text-xs">
          <label className="flex cursor-pointer items-center gap-1.5 font-medium text-ink-primary">
            <input
              type="radio"
              name="holdings-donut-basis"
              checked={basis === "current"}
              onChange={() => setBasis("current")}
              className="accent-brand"
            />
            Current
          </label>
          <label className="flex cursor-pointer items-center gap-1.5 font-medium text-ink-primary">
            <input
              type="radio"
              name="holdings-donut-basis"
              checked={basis === "invested"}
              onChange={() => setBasis("invested")}
              className="accent-brand"
            />
            Invested
          </label>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <div className="space-y-2">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
            Stock Weight Allocation
          </div>
          <DonutChart centerLabel="Stocks" slices={stockSlices} />
        </div>
        <div className="space-y-2">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
            Sector Diversification
          </div>
          <DonutChart centerLabel="Sectors" slices={sectorSlices} />
        </div>
      </div>
    </div>
  );
}
