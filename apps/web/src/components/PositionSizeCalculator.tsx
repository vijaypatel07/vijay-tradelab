"use client";

import React, { useEffect, useMemo, useState } from "react";
import { Calculator } from "lucide-react";
import { cn } from "@/lib/cn";
import { formatINR } from "@/lib/format";

export interface PositionCalcPrefill {
  symbol?: string;
  entry?: number;
  stopLoss?: number;
  target?: number;
}

interface PositionSizeCalculatorProps {
  prefill?: PositionCalcPrefill | null;
  defaultCapital?: number;
}

const CAPITAL_PRESETS = [
  { label: "₹50k", value: 50000 },
  { label: "₹1L", value: 100000 },
  { label: "₹5L", value: 500000 },
  { label: "₹10L", value: 1000000 },
];

const RISK_PRESETS = [0.5, 1, 1.5, 2];

export function PositionSizeCalculator({
  prefill,
  defaultCapital = 500000,
}: PositionSizeCalculatorProps) {
  const [capital, setCapital] = useState<string>(String(defaultCapital));
  const [riskPct, setRiskPct] = useState<string>("1");
  const [entry, setEntry] = useState<string>("1000");
  const [stopLoss, setStopLoss] = useState<string>("940");
  const [target, setTarget] = useState<string>("1150");
  const [activeSymbol, setActiveSymbol] = useState<string | null>(null);

  useEffect(() => {
    if (!prefill) return;
    if (prefill.symbol) setActiveSymbol(prefill.symbol);
    if (prefill.entry && prefill.entry > 0) setEntry(prefill.entry.toFixed(2));
    if (prefill.stopLoss && prefill.stopLoss > 0) setStopLoss(prefill.stopLoss.toFixed(2));
    if (prefill.target && prefill.target > 0) setTarget(prefill.target.toFixed(2));
  }, [prefill]);

  const calc = useMemo(() => {
    const cap = Math.max(0, Number(capital) || 0);
    const rPct = Math.max(0, Math.min(10, Number(riskPct) || 0));
    const e = Math.max(0, Number(entry) || 0);
    const sl = Math.max(0, Number(stopLoss) || 0);
    const t = Math.max(0, Number(target) || 0);

    const maxRisk = (cap * rPct) / 100;
    const riskPerShare = Math.abs(e - sl);
    const valid = cap > 0 && e > 0 && riskPerShare > 0;

    const rawQty = valid ? Math.floor(maxRisk / riskPerShare) : 0;
    const maxAffordableQty = e > 0 ? Math.floor(cap / e) : 0;
    const qty = Math.min(rawQty, maxAffordableQty);
    const cappedByCapital = rawQty > maxAffordableQty;
    const posValue = qty * e;
    const allocationPct = cap > 0 ? (posValue / cap) * 100 : 0;
    const actualRisk = qty * riskPerShare;
    const rewardPerShare = t > 0 ? Math.abs(t - e) : 0;
    const estReward = qty * rewardPerShare;
    const rr = riskPerShare > 0 && rewardPerShare > 0 ? rewardPerShare / riskPerShare : 0;
    const stopPct = e > 0 ? (riskPerShare / e) * 100 : 0;

    return {
      valid,
      maxRisk,
      riskPerShare,
      qty,
      cappedByCapital,
      posValue,
      allocationPct,
      actualRisk,
      estReward,
      rr,
      stopPct,
    };
  }, [capital, riskPct, entry, stopLoss, target]);

  return (
    <section id="position-calculator" className="ph-card space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="ph-kicker flex items-center gap-1.5">
            <Calculator className="h-3 w-3 text-brand" />
            100% Free · Client-side math
          </div>
          <h2 className="mt-0.5 text-lg font-extrabold tracking-tight text-ink-primary">
            Swing &amp; Positional Position Size Calculator
          </h2>
        </div>
        {activeSymbol && (
          <span className="rounded-full border border-brand/30 bg-brand/10 px-2.5 py-0.5 font-mono text-[11px] font-bold text-brand">
            Prefilled: {activeSymbol}
          </span>
        )}
      </div>

      <div className="grid gap-4 lg:grid-cols-[1.15fr_1fr]">
        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <label className="block space-y-1 text-[11px] font-semibold text-ink-secondary">
              <span>Account Capital (₹)</span>
              <input
                type="number"
                min={0}
                step={10000}
                value={capital}
                onChange={(e) => setCapital(e.target.value)}
                className="input-terminal w-full px-3 py-2 font-mono text-xs"
              />
              <div className="flex flex-wrap gap-1 pt-0.5">
                {CAPITAL_PRESETS.map((p) => (
                  <button
                    key={p.label}
                    type="button"
                    onClick={() => setCapital(String(p.value))}
                    className={cn(
                      "rounded-md border px-1.5 py-0.5 font-mono text-[10px] font-semibold transition",
                      Number(capital) === p.value
                        ? "border-brand bg-brand/15 text-brand"
                        : "border-subtle bg-elevated text-ink-muted hover:text-ink-primary"
                    )}
                  >
                    {p.label}
                  </button>
                ))}
              </div>
            </label>

            <label className="block space-y-1 text-[11px] font-semibold text-ink-secondary">
              <span>Risk per Trade (%)</span>
              <input
                type="number"
                min={0.1}
                max={10}
                step={0.25}
                value={riskPct}
                onChange={(e) => setRiskPct(e.target.value)}
                className="input-terminal w-full px-3 py-2 font-mono text-xs"
              />
              <div className="flex flex-wrap gap-1 pt-0.5">
                {RISK_PRESETS.map((r) => (
                  <button
                    key={r}
                    type="button"
                    onClick={() => setRiskPct(String(r))}
                    className={cn(
                      "rounded-md border px-1.5 py-0.5 font-mono text-[10px] font-semibold transition",
                      Number(riskPct) === r
                        ? "border-brand bg-brand/15 text-brand"
                        : "border-subtle bg-elevated text-ink-muted hover:text-ink-primary"
                    )}
                  >
                    {r}%
                  </button>
                ))}
              </div>
            </label>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <label className="block space-y-1 text-[11px] font-semibold text-ink-secondary">
              <span>Entry (₹)</span>
              <input
                type="number"
                min={0}
                step={0.5}
                value={entry}
                onChange={(e) => setEntry(e.target.value)}
                className="input-terminal w-full px-2.5 py-2 font-mono text-xs"
              />
            </label>
            <label className="block space-y-1 text-[11px] font-semibold text-ink-secondary">
              <span>Stop-Loss (₹)</span>
              <input
                type="number"
                min={0}
                step={0.5}
                value={stopLoss}
                onChange={(e) => setStopLoss(e.target.value)}
                className="input-terminal w-full px-2.5 py-2 font-mono text-xs"
              />
            </label>
            <label className="block space-y-1 text-[11px] font-semibold text-ink-secondary">
              <span>Target 1 (₹)</span>
              <input
                type="number"
                min={0}
                step={0.5}
                value={target}
                onChange={(e) => setTarget(e.target.value)}
                className="input-terminal w-full px-2.5 py-2 font-mono text-xs"
              />
            </label>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2.5 rounded-xl border border-subtle bg-elevated/60 p-3.5">
          <div>
            <div className="text-[10px] font-bold uppercase tracking-wider text-ink-muted">
              Recommended Qty
            </div>
            <div className="mt-1 font-mono text-2xl font-extrabold text-brand">
              {calc.qty.toLocaleString("en-IN")}
            </div>
            <div className="text-[10px] text-ink-muted">
              {calc.cappedByCapital ? "Capped by available capital" : "shares to buy"}
            </div>
          </div>

          <div>
            <div className="text-[10px] font-bold uppercase tracking-wider text-ink-muted">
              Position Value
            </div>
            <div className="mt-1 font-mono text-lg font-extrabold text-ink-primary">
              {formatINR(calc.posValue, { decimals: 0 })}
            </div>
            <div className="text-[10px] text-ink-muted">
              {calc.allocationPct.toFixed(1)}% of capital
            </div>
          </div>

          <div>
            <div className="text-[10px] font-bold uppercase tracking-wider text-ink-muted">
              Risk Amount
            </div>
            <div className="mt-0.5 font-mono text-sm font-bold text-bear">
              {formatINR(calc.actualRisk, { decimals: 0 })}
            </div>
            <div className="text-[10px] text-ink-muted">
              SL distance {calc.stopPct.toFixed(2)}%
            </div>
          </div>

          <div>
            <div className="text-[10px] font-bold uppercase tracking-wider text-ink-muted">
              Est. Reward / R:R
            </div>
            <div className="mt-0.5 font-mono text-sm font-bold text-bull">
              {formatINR(calc.estReward, { decimals: 0 })}
            </div>
            <div className="text-[10px] font-semibold text-ink-secondary">
              {calc.rr > 0 ? `1 : ${calc.rr.toFixed(2)}` : "Enter target"}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
