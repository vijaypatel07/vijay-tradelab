"use client";

import React from "react";
import Link from "next/link";
import { ArrowRight, FlaskConical, ShieldCheck, Sliders, Sparkles } from "lucide-react";

export default function StrategyLabPage() {
  return (
    <div className="mx-auto max-w-[1280px] space-y-6">
      <div>
        <div className="ph-kicker flex items-center gap-1.5">
          <Sliders className="h-3 w-3 text-brand" />
          Swing &amp; Positional Strategies · Existing Rules Preserved
        </div>
        <h1 className="mt-1 text-2xl font-extrabold tracking-tight text-ink-primary">
          Strategy Lab
        </h1>
        <p className="mt-1 max-w-2xl text-xs leading-relaxed text-ink-muted">
          Manage and validate your two core strategies — <strong>S&amp;P1</strong> and{" "}
          <strong>S&amp;P2</strong> — using their exact documented definitions. No rules are invented or overwritten.
        </p>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <div className="ph-card flex flex-col justify-between space-y-4">
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-brand/10 px-2.5 py-0.5 text-[10px] font-bold uppercase text-brand">
                <Sparkles className="h-3 w-3" /> S&amp;P1
              </span>
              <span className="font-mono text-[10px] text-ink-muted">Multi-factor scoring</span>
            </div>
            <h2 className="text-lg font-extrabold text-ink-primary">
              S&amp;P1 · AI Stock Analyst
            </h2>
            <p className="text-xs leading-relaxed text-ink-secondary">
              Deterministic multi-factor scoring engine across NSE universes:
            </p>
            <ul className="space-y-1 text-xs text-ink-secondary">
              <li>• <strong>Swing weights:</strong> Technical 55%, News &amp; Internet 20%, Stock Mood 15%, Fundamental 10%</li>
              <li>• <strong>Positional weights:</strong> Fundamental 40%, Technical 25%, Stock Mood 20%, News &amp; Internet 15%</li>
              <li>• Default minimum BUY score: <span className="font-mono font-bold">70</span> (editable down to 50)</li>
            </ul>
          </div>
          <div className="flex flex-wrap gap-2 pt-2">
            <Link
              href="/sp1"
              className="inline-flex items-center gap-1.5 rounded-lg bg-brand px-3.5 py-2 text-xs font-bold text-white transition hover:bg-[#175BB5]"
            >
              Open S&amp;P1 Screener <ArrowRight className="h-3.5 w-3.5" />
            </Link>
            <Link
              href="/backtest"
              className="inline-flex items-center gap-1.5 rounded-lg border border-subtle bg-elevated px-3.5 py-2 text-xs font-semibold text-ink-primary transition hover:border-brand/50"
            >
              <FlaskConical className="h-3.5 w-3.5" /> Backtest
            </Link>
          </div>
        </div>

        <div className="ph-card flex flex-col justify-between space-y-4">
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-[10px] font-bold uppercase text-bull">
                <ShieldCheck className="h-3 w-3" /> S&amp;P2
              </span>
              <span className="font-mono text-[10px] text-ink-muted">config.toml rules</span>
            </div>
            <h2 className="text-lg font-extrabold text-ink-primary">
              S&amp;P2 · Rule-Based Signals
            </h2>
            <p className="text-xs leading-relaxed text-ink-secondary">
              Strict checklist engine with Nifty 200-DMA + breadth ≥ 40% regime gate:
            </p>
            <ul className="space-y-1 text-xs text-ink-secondary">
              <li>• <strong>Swing (2–15d):</strong> 30w EMA, EMA20&gt;EMA50, ADX&gt;20, 6m RS top 30%, 1.5R/3R, 10d time stop</li>
              <li>• <strong>Positional:</strong> 10w&gt;30w EMA rising, 6m+12m RS top 25%, within 15% of 52W high, 2R/4R, trail</li>
              <li>• <strong>Risk model:</strong> ₹5,00,000 capital · 1% risk/trade · 20% max position · 1% ADV cap</li>
            </ul>
          </div>
          <div className="flex flex-wrap gap-2 pt-2">
            <Link
              href="/sp2"
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-bold text-white transition hover:bg-emerald-700"
            >
              Open S&amp;P2 Signals <ArrowRight className="h-3.5 w-3.5" />
            </Link>
            <Link
              href="/backtest"
              className="inline-flex items-center gap-1.5 rounded-lg border border-subtle bg-elevated px-3.5 py-2 text-xs font-semibold text-ink-primary transition hover:border-brand/50"
            >
              <FlaskConical className="h-3.5 w-3.5" /> Backtest
            </Link>
          </div>
        </div>
      </div>

      <div className="ph-card">
        <div className="text-xs font-bold text-ink-primary">
          Editable Condition Builder (Milestone 7)
        </div>
        <p className="mt-1 text-xs text-ink-muted">
          Per-user saved overrides for S&amp;P1 &amp; S&amp;P2 entry/exit conditions, custom EMA/RSI/MACD/volume thresholds, and direct Trade Lab paper-strategy linking will be wired here in Milestone 7.
        </p>
      </div>
    </div>
  );
}
