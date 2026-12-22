"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  CandlestickChart,
  FlaskConical,
  RotateCcw,
  Save,
  ShieldCheck,
  Sliders,
  Sparkles,
} from "lucide-react";
import { GlidingTabs } from "@/components/GlidingTabs";

interface StrategyOverride {
  minScore: number;
  maxRiskPct: number;
  maxPositionPct: number;
  targetRR: number;
  stopAtrMult: number;
  timeframe: "daily" | "weekly";
  rsiMin: number;
  rsiMax: number;
  requireAboveEma50: boolean;
  minRelVolume: number;
  notes: string;
}

const DEFAULT_SP1: StrategyOverride = {
  minScore: 70,
  maxRiskPct: 1.0,
  maxPositionPct: 20,
  targetRR: 2.5,
  stopAtrMult: 2.0,
  timeframe: "daily",
  rsiMin: 50,
  rsiMax: 75,
  requireAboveEma50: true,
  minRelVolume: 1.0,
  notes:
    "Preserves existing S&P1 weights (Swing: Tech 55% / News 20% / Mood 15% / Fund 10%; Positional: Fund 40% / Tech 25% / Mood 20% / News 15%).",
};

const DEFAULT_SP2: StrategyOverride = {
  minScore: 70,
  maxRiskPct: 1.0,
  maxPositionPct: 20,
  targetRR: 3.0,
  stopAtrMult: 2.5,
  timeframe: "weekly",
  rsiMin: 45,
  rsiMax: 75,
  requireAboveEma50: true,
  minRelVolume: 1.5,
  notes:
    "Preserves existing S&P2 config.toml rules (Nifty > 200-DMA & breadth ≥ 40% regime gate; Swing 1.5R/3R 10d time stop; Positional 2R/4R 10w EMA trail; ₹5,00,000 capital).",
};

const STORAGE_KEY = "vtl_strategy_lab_overrides_v1";

export default function StrategyLabPage() {
  const [active, setActive] = useState<"sp1" | "sp2">("sp1");
  const [sp1, setSp1] = useState<StrategyOverride>(DEFAULT_SP1);
  const [sp2, setSp2] = useState<StrategyOverride>(DEFAULT_SP2);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) return;
      const parsed = JSON.parse(raw) as { sp1?: StrategyOverride; sp2?: StrategyOverride };
      if (parsed.sp1) setSp1({ ...DEFAULT_SP1, ...parsed.sp1 });
      if (parsed.sp2) setSp2({ ...DEFAULT_SP2, ...parsed.sp2 });
    } catch {
      /* ignore corrupt storage */
    }
  }, []);

  const current = active === "sp1" ? sp1 : sp2;
  const setCurrent = (patch: Partial<StrategyOverride>) => {
    setSavedMsg(null);
    if (active === "sp1") setSp1((prev) => ({ ...prev, ...patch }));
    else setSp2((prev) => ({ ...prev, ...patch }));
  };

  const handleSave = () => {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ sp1, sp2 }));
      setSavedMsg(`Saved ${active.toUpperCase()} personal override configuration.`);
    } catch {
      setSavedMsg("Could not save to browser storage.");
    }
  };

  const handleReset = () => {
    if (active === "sp1") setSp1(DEFAULT_SP1);
    else setSp2(DEFAULT_SP2);
    setSavedMsg(`Reset ${active.toUpperCase()} to verified project defaults.`);
  };

  return (
    <div className="mx-auto max-w-[1280px] space-y-6">
      <div>
        <div className="ph-kicker flex items-center gap-1.5">
          <Sliders className="h-3 w-3 text-brand" />
          Swing &amp; Positional Strategies · Verified Defaults Preserved
        </div>
        <h1 className="mt-1 text-2xl font-extrabold tracking-tight text-ink-primary">
          Strategy Lab
        </h1>
        <p className="mt-1 max-w-2xl text-xs leading-relaxed text-ink-muted">
          Inspect your two existing production strategies (<strong>S&amp;P1</strong> &amp; <strong>S&amp;P2</strong>) and save personal workspace override parameters without mutating backend defaults.
        </p>
      </div>

      {/* Summary cards */}
      <div className="grid gap-4 md:grid-cols-2">
        <div className="ph-card flex flex-col justify-between gap-3">
          <div className="space-y-1.5">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-brand/10 px-2.5 py-0.5 text-[10px] font-bold uppercase text-brand">
              <Sparkles className="h-3 w-3" /> S&amp;P1 · Multi-Factor
            </span>
            <h2 className="text-base font-extrabold text-ink-primary">
              S&amp;P1 · AI Stock Analyst
            </h2>
            <p className="text-xs text-ink-secondary">
              Swing: Technical 55% · News 20% · Mood 15% · Fundamental 10%. Positional: Fundamental 40% · Technical 25% · Mood 20% · News 15%.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Link href="/sp1" className="inline-flex items-center gap-1.5 rounded-lg bg-brand px-3 py-1.5 text-xs font-bold text-white hover:bg-[#175BB5]">
              Run Screener <ArrowRight className="h-3.5 w-3.5" />
            </Link>
            <Link href="/backtest" className="inline-flex items-center gap-1.5 rounded-lg border border-subtle bg-elevated px-3 py-1.5 text-xs font-semibold text-ink-primary hover:border-brand/50">
              <FlaskConical className="h-3.5 w-3.5" /> Backtest
            </Link>
            <Link href="/desk" className="inline-flex items-center gap-1.5 rounded-lg border border-subtle bg-elevated px-3 py-1.5 text-xs font-semibold text-ink-primary hover:border-brand/50">
              <CandlestickChart className="h-3.5 w-3.5" /> Trade Lab
            </Link>
          </div>
        </div>

        <div className="ph-card flex flex-col justify-between gap-3">
          <div className="space-y-1.5">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-[10px] font-bold uppercase text-bull">
              <ShieldCheck className="h-3 w-3" /> S&amp;P2 · config.toml
            </span>
            <h2 className="text-base font-extrabold text-ink-primary">
              S&amp;P2 · Deterministic Rule Engine
            </h2>
            <p className="text-xs text-ink-secondary">
              Nifty &gt; 200-DMA &amp; breadth ≥ 40% regime gate. Swing (1.5R/3R, 10d stop), Positional (2R/4R, 10w EMA trail). Capital ₹5,00,000.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Link href="/sp2" className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-emerald-700">
              Check Signals <ArrowRight className="h-3.5 w-3.5" />
            </Link>
            <Link href="/backtest" className="inline-flex items-center gap-1.5 rounded-lg border border-subtle bg-elevated px-3 py-1.5 text-xs font-semibold text-ink-primary hover:border-brand/50">
              <FlaskConical className="h-3.5 w-3.5" /> Backtest
            </Link>
            <Link href="/desk" className="inline-flex items-center gap-1.5 rounded-lg border border-subtle bg-elevated px-3 py-1.5 text-xs font-semibold text-ink-primary hover:border-brand/50">
              <CandlestickChart className="h-3.5 w-3.5" /> Trade Lab
            </Link>
          </div>
        </div>
      </div>

      {/* Editable Strategy Parameter Builder */}
      <section className="ph-card space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-extrabold text-ink-primary">
              Personal Strategy Parameter Builder
            </h2>
            <p className="text-[11px] text-ink-muted">
              Saved per browser workspace without modifying backend `config.toml` defaults.
            </p>
          </div>
          <GlidingTabs
            ariaLabel="Choose strategy to edit"
            value={active}
            onChange={(v) => {
              setSavedMsg(null);
              setActive(v);
            }}
            options={[
              { value: "sp1", label: "S&P1 Overrides" },
              { value: "sp2", label: "S&P2 Overrides" },
            ]}
          />
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <label className="space-y-1 text-xs text-ink-secondary">
            <span>Min Signal Score</span>
            <input
              type="number"
              min={50}
              max={100}
              value={current.minScore}
              onChange={(e) => setCurrent({ minScore: Number(e.target.value) })}
              className="input-terminal num-mono w-full px-3 py-2"
            />
          </label>
          <label className="space-y-1 text-xs text-ink-secondary">
            <span>Risk per Trade (%)</span>
            <input
              type="number"
              min={0.25}
              max={5}
              step={0.25}
              value={current.maxRiskPct}
              onChange={(e) => setCurrent({ maxRiskPct: Number(e.target.value) })}
              className="input-terminal num-mono w-full px-3 py-2"
            />
          </label>
          <label className="space-y-1 text-xs text-ink-secondary">
            <span>Max Position Size (%)</span>
            <input
              type="number"
              min={5}
              max={50}
              value={current.maxPositionPct}
              onChange={(e) => setCurrent({ maxPositionPct: Number(e.target.value) })}
              className="input-terminal num-mono w-full px-3 py-2"
            />
          </label>
          <label className="space-y-1 text-xs text-ink-secondary">
            <span>Target Risk:Reward</span>
            <input
              type="number"
              min={1}
              max={10}
              step={0.5}
              value={current.targetRR}
              onChange={(e) => setCurrent({ targetRR: Number(e.target.value) })}
              className="input-terminal num-mono w-full px-3 py-2"
            />
          </label>
          <label className="space-y-1 text-xs text-ink-secondary">
            <span>Stop-Loss ATR Multiple</span>
            <input
              type="number"
              min={0.5}
              max={6}
              step={0.25}
              value={current.stopAtrMult}
              onChange={(e) => setCurrent({ stopAtrMult: Number(e.target.value) })}
              className="input-terminal num-mono w-full px-3 py-2"
            />
          </label>
          <label className="space-y-1 text-xs text-ink-secondary">
            <span>RSI Range (Min–Max)</span>
            <div className="flex gap-1.5">
              <input
                type="number"
                min={0}
                max={100}
                value={current.rsiMin}
                onChange={(e) => setCurrent({ rsiMin: Number(e.target.value) })}
                className="input-terminal num-mono w-full px-2 py-2"
              />
              <input
                type="number"
                min={0}
                max={100}
                value={current.rsiMax}
                onChange={(e) => setCurrent({ rsiMax: Number(e.target.value) })}
                className="input-terminal num-mono w-full px-2 py-2"
              />
            </div>
          </label>
          <label className="space-y-1 text-xs text-ink-secondary">
            <span>Min Relative Volume (×)</span>
            <input
              type="number"
              min={0.5}
              max={5}
              step={0.1}
              value={current.minRelVolume}
              onChange={(e) => setCurrent({ minRelVolume: Number(e.target.value) })}
              className="input-terminal num-mono w-full px-3 py-2"
            />
          </label>
          <label className="space-y-1 text-xs text-ink-secondary">
            <span>Primary Timeframe</span>
            <select
              value={current.timeframe}
              onChange={(e) => setCurrent({ timeframe: e.target.value as "daily" | "weekly" })}
              className="input-terminal w-full px-3 py-2"
            >
              <option value="daily">Daily</option>
              <option value="weekly">Weekly</option>
            </select>
          </label>
        </div>

        <label className="flex items-center gap-2 text-xs text-ink-secondary">
          <input
            type="checkbox"
            checked={current.requireAboveEma50}
            onChange={(e) => setCurrent({ requireAboveEma50: e.target.checked })}
            className="accent-brand"
          />
          Require price above EMA 50 (trend confirmation)
        </label>

        <label className="block space-y-1 text-xs text-ink-secondary">
          <span>Entry / Exit Notes &amp; Invalidation Rules</span>
          <textarea
            rows={3}
            value={current.notes}
            onChange={(e) => setCurrent({ notes: e.target.value })}
            className="input-terminal w-full px-3 py-2 text-xs"
          />
        </label>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-subtle pt-3">
          <div className="text-xs font-semibold text-bull">{savedMsg}</div>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={handleReset}
              className="inline-flex items-center gap-1.5 rounded-lg border border-subtle bg-elevated px-3 py-2 text-xs font-semibold text-ink-secondary hover:border-brand/50 hover:text-ink-primary"
            >
              <RotateCcw className="h-3.5 w-3.5" /> Reset Defaults
            </button>
            <button
              type="button"
              onClick={handleSave}
              className="inline-flex items-center gap-1.5 rounded-lg bg-brand px-4 py-2 text-xs font-bold text-white hover:bg-[#175BB5]"
            >
              <Save className="h-3.5 w-3.5" /> Save {active.toUpperCase()} Settings
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}
