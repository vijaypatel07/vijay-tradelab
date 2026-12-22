"use client";

import React from "react";
import { Gauge } from "lucide-react";
import { cn } from "@/lib/cn";

export interface MoodSubFactor {
  label: string;
  value: number; // 0..100
  hint: string;
}

interface MarketMoodGaugeProps {
  score: number; // 0..100
  label: string;
  loading?: boolean;
  factors: MoodSubFactor[];
}

function moodTone(score: number): string {
  if (score >= 70) return "bg-emerald-500/15 text-bull";
  if (score >= 55) return "bg-sky-500/15 text-sky-700 dark:text-sky-300";
  if (score >= 40) return "bg-amber-500/15 text-warn";
  return "bg-rose-500/15 text-bear";
}

function factorBarColor(v: number): string {
  if (v >= 65) return "bg-emerald-500";
  if (v >= 45) return "bg-amber-500";
  return "bg-rose-500";
}

export function MarketMoodGauge({
  score,
  label,
  loading = false,
  factors,
}: MarketMoodGaugeProps) {
  const safe = Math.max(0, Math.min(100, Math.round(loading ? 50 : score)));
  // Map 0..100 -> -90deg..+90deg
  const needleDeg = -90 + (safe / 100) * 180;

  return (
    <div className="ph-card flex h-full flex-col justify-between">
      <div className="flex items-center justify-between gap-2">
        <div>
          <span className="ph-kicker">Market Mood · Swing &amp; Positional</span>
          <div className="mt-0.5 text-sm font-extrabold tracking-tight text-ink-primary">
            Fear &amp; Greed Index
          </div>
        </div>
        <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-brand/10 text-brand">
          <Gauge className="h-4 w-4" />
        </span>
      </div>

      {/* Animated SVG semicircle gauge */}
      <div className="mt-2 flex flex-col items-center">
        <svg
          viewBox="0 0 200 112"
          className="h-28 w-full max-w-[230px]"
          role="img"
          aria-label={`Market mood score ${safe} out of 100, ${label}`}
        >
          <defs>
            <linearGradient id="vtl-mood-arc" x1="0%" y1="0%" x2="100%" y2="0%">
              <stop offset="0%" stopColor="#ef4444" />
              <stop offset="35%" stopColor="#f59e0b" />
              <stop offset="65%" stopColor="#38bdf8" />
              <stop offset="100%" stopColor="#10b981" />
            </linearGradient>
          </defs>
          {/* Background track */}
          <path
            d="M 20 96 A 80 80 0 0 1 180 96"
            fill="none"
            stroke="var(--border-subtle)"
            strokeWidth="14"
            strokeLinecap="round"
          />
          {/* Colored gradient arc */}
          <path
            d="M 20 96 A 80 80 0 0 1 180 96"
            fill="none"
            stroke="url(#vtl-mood-arc)"
            strokeWidth="12"
            strokeLinecap="round"
            opacity="0.92"
          />
          {/* Tick labels */}
          <text x="16" y="109" fontSize="8" fill="var(--text-muted)" fontWeight="700">
            FEAR
          </text>
          <text
            x="100"
            y="11"
            fontSize="8"
            fill="var(--text-muted)"
            textAnchor="middle"
            fontWeight="700"
          >
            NEUTRAL
          </text>
          <text
            x="184"
            y="109"
            fontSize="8"
            fill="var(--text-muted)"
            textAnchor="end"
            fontWeight="700"
          >
            GREED
          </text>

          {/* Sweeping needle */}
          <g
            key={safe}
            className="vtl-needle"
            style={{ ["--needle-deg" as string]: `${needleDeg}deg` }}
          >
            <line
              x1="100"
              y1="96"
              x2="100"
              y2="28"
              stroke="var(--text-primary)"
              strokeWidth="3"
              strokeLinecap="round"
            />
            <circle cx="100" cy="96" r="6" fill="var(--text-primary)" />
            <circle cx="100" cy="96" r="2.6" fill="var(--accent-gold)" />
          </g>
        </svg>

        <div className="-mt-1 flex items-center gap-2">
          <span className="font-mono text-3xl font-extrabold tracking-tight text-ink-primary">
            {loading ? "—" : safe}
          </span>
          <span className="text-xs font-bold text-ink-muted">/100</span>
          <span
            className={cn(
              "rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wide",
              loading ? "bg-elevated text-ink-muted" : moodTone(safe)
            )}
          >
            {loading ? "…" : label}
          </span>
        </div>
      </div>

      {/* 4 equal-weight sub-factor bars */}
      <div className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2 border-t border-subtle pt-3">
        {factors.slice(0, 4).map((f) => {
          const pct = Math.max(0, Math.min(100, Math.round(f.value)));
          return (
            <div key={f.label} title={f.hint}>
              <div className="flex items-center justify-between text-[10px]">
                <span className="truncate font-semibold text-ink-secondary">
                  {f.label}
                </span>
                <span className="font-mono font-bold text-ink-primary">
                  {loading ? "…" : pct}
                </span>
              </div>
              <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-elevated">
                <div
                  className={cn("h-full rounded-full transition-all duration-500", factorBarColor(pct))}
                  style={{ width: `${loading ? 0 : pct}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
