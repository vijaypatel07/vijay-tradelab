"use client";

import React from "react";
import Link from "next/link";
import {
  BarChart3,
  BookOpen,
  Calculator,
  CandlestickChart,
  FlaskConical,
  GitCompare,
  Layers,
  LayoutGrid,
  LineChart,
  Radar,
  ShieldCheck,
  Sliders,
  Sparkles,
  Star,
  Target,
} from "lucide-react";

const TOOL_TILES = [
  { href: "/screens", label: "Screens", icon: Target, cls: "bg-emerald-500/15 text-emerald-400" },
  { href: "/sp1", label: "Swing Screener", icon: Sparkles, cls: "bg-sky-500/15 text-sky-400" },
  { href: "/treemap", label: "Heatmap", icon: LayoutGrid, cls: "bg-orange-500/15 text-orange-400" },
  { href: "/chart", label: "Charts", icon: LineChart, cls: "bg-blue-500/15 text-blue-400" },
  { href: "/sp2", label: "Positional", icon: ShieldCheck, cls: "bg-emerald-500/15 text-emerald-400" },
  { href: "/scanner", label: "Scanner", icon: Radar, cls: "bg-violet-500/15 text-violet-400" },
  { href: "/backtest", label: "Backtest", icon: FlaskConical, cls: "bg-amber-500/15 text-amber-400" },
  { href: "/desk", label: "Trade Lab", icon: CandlestickChart, cls: "bg-cyan-500/15 text-cyan-400" },
  { href: "/watchlist", label: "Watchlist", icon: Star, cls: "bg-yellow-500/15 text-yellow-400" },
  { href: "/holdings", label: "Holdings", icon: Layers, cls: "bg-teal-500/15 text-teal-400" },
  { href: "/journal", label: "Journal", icon: BookOpen, cls: "bg-pink-500/15 text-pink-400" },
  { href: "/analytics", label: "Analytics", icon: BarChart3, cls: "bg-indigo-500/15 text-indigo-400" },
  { href: "/strategy-lab", label: "Strategy Lab", icon: Sliders, cls: "bg-emerald-500/15 text-emerald-300" },
  { href: "/compare", label: "Compare", icon: GitCompare, cls: "bg-sky-500/15 text-sky-300" },
  { href: "/tools/position-size", label: "Position Size", icon: Calculator, cls: "bg-orange-500/15 text-orange-400" },
];

export function AllToolsCompactCard() {
  return (
    <div className="ph-card flex h-full flex-col p-4">
      <div className="mb-3 flex items-center justify-between gap-2 border-b border-subtle pb-2.5">
        <h2 className="text-sm font-extrabold tracking-tight text-ink-primary">
          All Tools
        </h2>
        <span className="rounded-md bg-emerald-500/15 px-2 py-0.5 text-[10px] font-bold text-bull">
          Free
        </span>
      </div>
      <div className="grid flex-1 grid-cols-3 gap-2">
        {TOOL_TILES.map((t) => {
          const Icon = t.icon;
          return (
            <Link
              key={t.href}
              href={t.href}
              className="group flex flex-col items-center justify-center gap-1.5 rounded-xl border border-transparent px-1.5 py-2.5 text-center transition hover:border-subtle hover:bg-elevated/70"
            >
              <span
                className={`flex h-9 w-9 items-center justify-center rounded-xl transition group-hover:scale-105 ${t.cls}`}
              >
                <Icon className="h-4 w-4" />
              </span>
              <span className="line-clamp-1 text-[10.5px] font-semibold text-ink-secondary group-hover:text-ink-primary">
                {t.label}
              </span>
            </Link>
          );
        })}
      </div>
    </div>
  );
}
