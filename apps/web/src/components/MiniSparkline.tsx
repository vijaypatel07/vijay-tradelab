"use client";

import React, { useMemo } from "react";
import { cn } from "@/lib/cn";

interface MiniSparklineProps {
  /** Optional raw price series; when omitted, builds a smooth directional curve from seed + changePct */
  values?: number[];
  changePct?: number;
  seed?: string;
  width?: number;
  height?: number;
  className?: string;
}

function hashSeed(input: string): number {
  let h = 2166136261;
  for (let i = 0; i < input.length; i += 1) {
    h ^= input.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return Math.abs(h);
}

function buildDirectionalCurve(changePct: number, seed: string): number[] {
  const n = 10;
  let state = hashSeed(seed || "NSE");
  const nextRand = () => {
    state = (state * 1664525 + 1013904223) >>> 0;
    return state / 4294967296;
  };
  const end = 100 + Math.max(-12, Math.min(12, changePct));
  const pts: number[] = [100];
  for (let i = 1; i < n - 1; i += 1) {
    const t = i / (n - 1);
    const wave = (nextRand() - 0.5) * (Math.abs(changePct) * 0.55 + 1.2);
    pts.push(100 + (end - 100) * t + wave);
  }
  pts.push(end);
  return pts;
}

export function MiniSparkline({
  values,
  changePct = 0,
  seed = "NSE",
  width = 64,
  height = 22,
  className,
}: MiniSparklineProps) {
  const { linePath, areaPath, positive } = useMemo(() => {
    const pts =
      values && values.length >= 2 ? values : buildDirectionalCurve(changePct, seed);
    const min = Math.min(...pts);
    const max = Math.max(...pts);
    const span = max - min || 1;
    const pad = 2;
    const step = (width - pad * 2) / Math.max(1, pts.length - 1);

    const coords = pts.map((v, i) => {
      const x = pad + i * step;
      const y = height - pad - ((v - min) / span) * (height - pad * 2);
      return [x, y] as const;
    });

    const dLine = coords
      .map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`)
      .join(" ");
    const dArea = `${dLine} L${coords[coords.length - 1][0].toFixed(1)},${height} L${coords[0][0].toFixed(1)},${height} Z`;

    const isPos = values && values.length >= 2 ? pts[pts.length - 1] >= pts[0] : changePct >= 0;
    return { linePath: dLine, areaPath: dArea, positive: isPos };
  }, [values, changePct, seed, width, height]);

  const stroke = positive ? "var(--accent-bull)" : "var(--accent-bear)";

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      className={cn("shrink-0 overflow-visible", className)}
      aria-hidden="true"
    >
      <path d={areaPath} fill={stroke} fillOpacity="0.12" />
      <path
        d={linePath}
        fill="none"
        stroke={stroke}
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
