"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import {
  ArrowDown,
  ArrowRight,
  ArrowUp,
  ArrowUpDown,
  CheckCircle2,
  Filter,
  Loader2,
  Play,
  RotateCcw,
} from "lucide-react";
import { CopyTickerButton } from "@/components/CopyTickerButton";
import { HelpTipTrigger } from "@/components/HelpTip";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatINR } from "@/lib/format";

type FunnelStageKey = "stage1" | "stage2" | "stage3" | "stage4" | "stage5";
type SortKey = "symbol" | "price" | "ret_20d_pct" | "adx" | "rsi" | "rvol" | "score";

const MAX_RESULTS_CAP = 200;

const UNIVERSE_OPTIONS: Array<{ id: string; label: string }> = [
  { id: "nifty500", label: "Nifty 500" },
  { id: "total_market_750", label: "Nifty Total Market (750)" },
  { id: "smallcap_250", label: "Nifty Smallcap 250" },
  { id: "smallcap_500", label: "Nifty Smallcap 500" },
  { id: "microcap_250", label: "Nifty Microcap 250" },
  { id: "all_nse_eq", label: "All NSE Equity (EQ)" },
];

interface DropdownDef {
  key: string;
  label: string;
  options: string[];
}

const STAGE_DEFS: Array<{
  id: FunnelStageKey;
  num: number;
  shortTitle: string;
  subtitle: string;
  filters: DropdownDef[];
}> = [
  {
    id: "stage1",
    num: 1,
    shortTitle: "Market Regime Gate",
    subtitle: "Macro trend & VIX gate",
    filters: [
      { key: "regime", label: "Market Regime", options: ["Bullish", "Neutral", "Bearish"] },
      { key: "vix_zone", label: "India VIX Zone", options: ["Low (<15)", "Moderate (15–25)", "High (>25)"] },
      { key: "breadth", label: "Market Breadth", options: ["Strong (>60%)", "Moderate (40–60%)", "Weak (<40%)"] },
      { key: "action", label: "Regime Action", options: ["Allow Long", "Allow Short", "No New Positions"] },
    ],
  },
  {
    id: "stage2",
    num: 2,
    shortTitle: "Sector Selection",
    subtitle: "Rotation & RS leaders",
    filters: [
      { key: "rotation_score", label: "Rotation Score", options: ["Strong In (≥65)", "In (50–65)", "Neutral (35–50)", "Out (<35)"] },
      { key: "quadrant", label: "Rotation Quadrant", options: ["Leading", "Improving", "Weakening", "Lagging"] },
      { key: "rs_vs_nifty", label: "Sector RS vs Nifty", options: ["Positive", "Negative"] },
    ],
  },
  {
    id: "stage3",
    num: 3,
    shortTitle: "Trend & Structure",
    subtitle: "EMA stack, ADX, RSI & RS",
    filters: [
      { key: "ema_alignment", label: "EMA Alignment", options: ["Fully Aligned (20>50>100)", "Developing (20>50, 50≈100)", "Not Aligned"] },
      { key: "price_vs_ema", label: "Price vs EMA", options: ["Above all", "Above 20 only", "Below all"] },
      { key: "ema_slope", label: "EMA Slope", options: ["All Up", "20&50 Up", "Flat", "Down"] },
      { key: "adx", label: "ADX(14)", options: ["Strong (≥25)", "Moderate (20–25)", "Weak (<20)"] },
      { key: "rsi_zone", label: "RSI(14) Zone", options: ["Bullish (50–70)", "Overbought (>70)", "Weak (<50)"] },
      { key: "rs_vs_nifty", label: "RS vs Nifty", options: ["Positive", "Negative"] },
      { key: "prox_52w", label: "52W Proximity", options: ["Within 5%", "5–15%", ">15% away"] },
    ],
  },
  {
    id: "stage4",
    num: 4,
    shortTitle: "Participation Quality",
    subtitle: "RVOL, vol trend & dry-up",
    filters: [
      { key: "rvol", label: "RVOL (20D)", options: ["≥2.0x", "1.5–2.0x", "1.0–1.5x", "<1.0x"] },
      { key: "vol_trend", label: "Volume Trend", options: ["Rising", "Flat", "Falling"] },
      { key: "turnover", label: "Turnover (20D Avg)", options: ["≥₹10 Cr", "₹5–10 Cr", "₹1–5 Cr", "<₹1 Cr"] },
      { key: "vol_dry_up", label: "Volume Dry-Up", options: ["Present", "Absent"] },
    ],
  },
  {
    id: "stage5",
    num: 5,
    shortTitle: "Catalyst & Flags",
    subtitle: "Annotations (non-blocking)",
    filters: [
      { key: "event", label: "Corporate Event", options: ["Results", "Order Win", "Business Update", "Management Change", "None"] },
      { key: "deal", label: "Bulk/Block Deal (5D)", options: ["Buy", "Sell", "None"] },
      { key: "fundamental", label: "Fundamental Quality", options: ["Strong", "Neutral", "Weak"] },
    ],
  },
];

function buildAnyFilters(): Record<string, Record<string, string[]>> {
  const out: Record<string, Record<string, string[]>> = {};
  for (const stage of STAGE_DEFS) {
    out[stage.id] = {};
    for (const f of stage.filters) {
      out[stage.id][f.key] = ["Any"];
    }
  }
  return out;
}

const SWING_PRESET: Record<string, Record<string, string[]>> = (() => {
  const base = buildAnyFilters();
  base.stage1.action = ["Allow Long"];
  base.stage3.price_vs_ema = ["Above all"];
  base.stage3.ema_slope = ["20&50 Up"];
  base.stage3.rsi_zone = ["Bullish (50–70)"];
  base.stage4.turnover = ["≥₹10 Cr"];
  return base;
})();

const POSITIONAL_PRESET: Record<string, Record<string, string[]>> = (() => {
  const base = buildAnyFilters();
  base.stage1.action = ["Allow Long"];
  base.stage3.ema_alignment = ["Fully Aligned (20>50>100)"];
  base.stage3.ema_slope = ["All Up"];
  base.stage3.rs_vs_nifty = ["Positive"];
  base.stage3.prox_52w = ["Within 5%"];
  base.stage4.turnover = ["≥₹10 Cr"];
  return base;
})();

export default function FunnelScanPage() {
  const [universe, setUniverse] = useState<string>("nifty500");
  const [filters, setFilters] = useState<Record<string, Record<string, string[]>>>(() =>
    buildAnyFilters()
  );
  const [mode, setMode] = useState<"strict" | "weighted">("strict");
  const [runningStage, setRunningStage] = useState<number | null>(null);
  const [activeStage, setActiveStage] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Awaited<ReturnType<typeof quantApi.runFunnerScan>> | null>(null);
  const [sortKey, setSortKey] = useState<SortKey>("score");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");

  function setFilterVal(stage: FunnelStageKey, key: string, val: string) {
    setFilters((prev) => ({
      ...prev,
      [stage]: {
        ...(prev[stage] ?? {}),
        [key]: [val],
      },
    }));
  }

  async function runUpToStage(
    stageNum: number,
    overrideFilters?: Record<string, Record<string, string[]>>
  ) {
    setRunningStage(stageNum);
    setError(null);
    try {
      const res = await quantApi.runFunnerScan({
        mode,
        universe,
        filters: overrideFilters ?? filters,
        up_to_stage: stageNum,
        max_results: MAX_RESULTS_CAP,
      });
      setResult(res);
      setActiveStage(stageNum);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Funnel Scan failed.");
    } finally {
      setRunningStage(null);
    }
  }

  function handleSort(key: SortKey) {
    if (sortKey === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir(key === "symbol" ? "asc" : "desc");
    }
  }

  function renderSortIcon(key: SortKey) {
    if (sortKey !== key) return <ArrowUpDown className="h-3 w-3 opacity-40" />;
    return sortDir === "asc" ? (
      <ArrowUp className="h-3 w-3 text-brand" />
    ) : (
      <ArrowDown className="h-3 w-3 text-brand" />
    );
  }

  const sortedCandidates = useMemo(() => {
    const list = (result?.candidates ?? []).slice(0, MAX_RESULTS_CAP);
    const dir = sortDir === "asc" ? 1 : -1;
    return [...list].sort((a, b) => {
      if (sortKey === "symbol") return a.symbol.localeCompare(b.symbol) * dir;
      return (a[sortKey] - b[sortKey]) * dir;
    });
  }, [result?.candidates, sortKey, sortDir]);

  const counts = result?.funnel_counts;
  const totalBeforeCap = result?.total_before_cap ?? sortedCandidates.length;
  const wasCapped = totalBeforeCap > MAX_RESULTS_CAP;

  return (
    <div className="space-y-4">
      {/* Top Bar */}
      <div className="panel flex flex-wrap items-center justify-between gap-3 px-4 py-3">
        <div>
          <div className="flex items-center gap-2">
            <Filter className="h-4 w-4 text-brand" />
            <h1 className="text-base font-extrabold text-ink-primary">
              Funnel Scan
            </h1>
            <span className="rounded border border-brand/35 bg-brand/10 px-2 py-0.5 font-mono text-[10px] font-bold text-brand">
              TOP {MAX_RESULTS_CAP} CAP / STAGE
            </span>
            <HelpTipTrigger
              title="Funnel Scan — Visual 5-Stage Pipeline"
              body="Run Stage 1 through Stage 5 step-by-step using the Run button under each stage card. Each stage displays at most the top 200 surviving stocks sorted by score. 'Any' skips a filter; 'All' explicitly accepts every option."
              ariaLabel="About Funnel Scan"
            />
          </div>
          <p className="text-[11px] text-ink-muted">
            Click <strong className="text-ink-secondary">Run</strong> under any stage to inspect its top {MAX_RESULTS_CAP} surviving stocks before moving to the next stage
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <select
            aria-label="Universe"
            value={universe}
            onChange={(e) => setUniverse(e.target.value)}
            className="input-terminal px-2.5 py-1.5 text-[11px] font-semibold"
          >
            {UNIVERSE_OPTIONS.map((u) => (
              <option key={u.id} value={u.id}>
                {u.label}
              </option>
            ))}
          </select>
          <div className="inline-flex rounded-md border border-subtle bg-elevated p-0.5 text-[11px] font-semibold">
            {(["strict", "weighted"] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setMode(m)}
                className={cn(
                  "rounded px-2.5 py-1 capitalize transition",
                  mode === m ? "bg-brand text-white" : "text-ink-secondary hover:text-ink-primary"
                )}
              >
                {m}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => {
              setFilters(SWING_PRESET);
              void runUpToStage(5, SWING_PRESET);
            }}
            className="rounded-md border border-subtle bg-elevated px-2.5 py-1.5 text-[11px] font-semibold text-ink-secondary hover:border-brand/50 hover:text-brand"
          >
            Swing Preset
          </button>
          <button
            type="button"
            onClick={() => {
              setFilters(POSITIONAL_PRESET);
              void runUpToStage(5, POSITIONAL_PRESET);
            }}
            className="rounded-md border border-subtle bg-elevated px-2.5 py-1.5 text-[11px] font-semibold text-ink-secondary hover:border-brand/50 hover:text-brand"
          >
            Positional Preset
          </button>
          <button
            type="button"
            onClick={() => {
              setFilters(buildAnyFilters());
              setResult(null);
              setActiveStage(null);
            }}
            className="inline-flex items-center gap-1 rounded-md border border-subtle bg-elevated px-2.5 py-1.5 text-[11px] font-semibold text-ink-muted hover:text-ink-primary"
          >
            <RotateCcw className="h-3 w-3" /> Reset
          </button>
          <button
            type="button"
            disabled={runningStage !== null}
            onClick={() => void runUpToStage(5)}
            className="inline-flex items-center gap-1.5 rounded-md bg-brand px-3.5 py-1.5 text-xs font-bold text-white hover:opacity-90 disabled:opacity-60"
          >
            {runningStage === 5 ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
            Run All (1→5)
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-md border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-bear">
          {error}
        </div>
      )}

      {/* Horizontal Visual Pipeline: Stage 1 → Stage 2 → Stage 3 → Stage 4 → Stage 5 */}
      <div className="overflow-x-auto pb-2">
        <div className="grid min-w-[980px] grid-cols-[1fr_18px_1fr_18px_1fr_18px_1fr_18px_1fr] items-stretch gap-1">
          {STAGE_DEFS.map((stage, idx) => {
            const isActive = activeStage === stage.num;
            const isDone = activeStage !== null && stage.num < activeStage;
            const isRunning = runningStage === stage.num;
            const stageCount = counts
              ? stage.num === 1
                ? counts.stage1
                : stage.num === 2
                  ? counts.stage2
                  : stage.num === 3
                    ? counts.stage3
                    : stage.num === 4
                      ? counts.stage4
                      : counts.stage5
              : null;

            return (
              <React.Fragment key={stage.id}>
                <div className="flex flex-col gap-2">
                  {/* Stage Step Pill Header */}
                  <div className="flex items-center justify-center">
                    <span
                      className={cn(
                        "inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-mono text-[11px] font-bold transition",
                        isActive
                          ? "border-brand bg-brand text-white"
                          : isDone
                            ? "border-emerald-500/45 bg-emerald-500/15 text-bull"
                            : "border-subtle bg-surface text-ink-secondary"
                      )}
                    >
                      {isDone && <CheckCircle2 className="h-3 w-3" />}
                      Stage {stage.num}
                      {activeStage !== null && stage.num <= activeStage && stageCount !== null && (
                        <span className="rounded bg-black/20 px-1.5 py-0.2 text-[10px]">
                          {stageCount}
                        </span>
                      )}
                    </span>
                  </div>

                  {/* Stage Filter Card */}
                  <div
                    className={cn(
                      "panel flex flex-1 flex-col justify-between p-3 transition",
                      isActive && "border-brand ring-1 ring-brand/40",
                      isDone && "border-emerald-500/35"
                    )}
                  >
                    <div className="space-y-2">
                      <div className="border-b border-subtle pb-2">
                        <div className="text-xs font-bold text-ink-primary">
                          {stage.shortTitle}
                        </div>
                        <div className="text-[10px] text-ink-muted">{stage.subtitle}</div>
                      </div>

                      <div className="space-y-1.5">
                        {stage.filters.map((f) => {
                          const curVal = filters[stage.id]?.[f.key]?.[0] ?? "Any";
                          return (
                            <label
                              key={f.key}
                              className="block space-y-0.5 text-[9.5px] font-semibold uppercase tracking-wider text-ink-muted"
                            >
                              <span>{f.label}</span>
                              <select
                                value={curVal}
                                onChange={(e) => setFilterVal(stage.id, f.key, e.target.value)}
                                className="input-terminal w-full px-2 py-1 text-[11px] normal-case"
                              >
                                <option value="Any">Any (skip)</option>
                                <option value="All">All options</option>
                                {f.options.map((opt) => (
                                  <option key={opt} value={opt}>
                                    {opt}
                                  </option>
                                ))}
                              </select>
                            </label>
                          );
                        })}
                      </div>
                    </div>
                  </div>

                  {/* Individual Run Button Directly Under Stage */}
                  <button
                    type="button"
                    disabled={runningStage !== null}
                    onClick={() => void runUpToStage(stage.num)}
                    className={cn(
                      "inline-flex w-full items-center justify-center gap-1.5 rounded-lg border py-1.5 text-xs font-bold transition disabled:opacity-60",
                      isActive
                        ? "border-brand bg-brand text-white"
                        : "border-subtle bg-surface text-ink-primary hover:border-brand hover:text-brand"
                    )}
                  >
                    {isRunning ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Play className="h-3 w-3" />
                    )}
                    {isRunning ? `Running S${stage.num}…` : `Run Stage ${stage.num}`}
                  </button>
                </div>

                {/* Connecting Arrow Between Stages */}
                {idx < STAGE_DEFS.length - 1 && (
                  <div className="flex items-center justify-center pt-10 text-ink-muted/70">
                    <ArrowRight
                      className={cn(
                        "h-4 w-4 transition",
                        activeStage !== null && stage.num < activeStage && "text-bull"
                      )}
                    />
                  </div>
                )}
              </React.Fragment>
            );
          })}
        </div>
      </div>

      {/* Horizontal Elimination Strip */}
      {result && result.eliminations.length > 0 && (
        <div className="panel flex flex-wrap items-center gap-2 px-3.5 py-2.5 text-[11px]">
          <span className="font-bold uppercase tracking-wider text-ink-muted">
            Eliminated:
          </span>
          {result.eliminations.map((el, i) => (
            <span
              key={`${el.stage}-${el.filter}-${i}`}
              className="inline-flex items-center gap-1.5 rounded-full border border-subtle bg-elevated px-2.5 py-0.5"
            >
              <span className="text-[10px] font-bold text-ink-muted">{el.stage}</span>
              <span className="text-ink-secondary">{el.filter}</span>
              <span className="num-mono font-bold text-bear">−{el.removed}</span>
            </span>
          ))}
        </div>
      )}

      {/* Full-Width Scanned Stocks Table (Max Top 200) */}
      <section className="panel min-w-0 overflow-hidden p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-bold text-ink-primary">
              {activeStage
                ? `Stage ${activeStage} Scanned Stocks (${sortedCandidates.length})`
                : "Scanned Stocks"}
            </h2>
            {wasCapped && (
              <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-2.5 py-0.5 text-[10px] font-bold text-warn">
                Showing top {MAX_RESULTS_CAP} of {totalBeforeCap} matches
              </span>
            )}
          </div>
          {result?.stage1_status && (
            <span className="rounded border border-subtle bg-elevated px-2.5 py-1 font-mono text-[10.5px] font-semibold text-ink-secondary">
              Nifty Regime: {result.stage1_status.regime} ·{" "}
              {result.stage1_status.nifty_ret_20d_pct >= 0 ? "+" : ""}
              {result.stage1_status.nifty_ret_20d_pct}% (20D)
            </span>
          )}
        </div>

        {!result ? (
          <div className="flex min-h-[200px] flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-subtle p-6 text-center text-xs text-ink-muted">
            <Filter className="h-5 w-5 text-brand" />
            <span>
              Click <strong className="text-ink-primary">Run Stage 1</strong> (or any stage above) to see the top {MAX_RESULTS_CAP} surviving stocks at that step.
            </span>
          </div>
        ) : result.status === "GATE_BLOCKED" ? (
          <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-5 text-xs text-warn">
            <div className="font-bold">Stage 1 Regime Gate Blocked</div>
            <p className="mt-1 text-ink-secondary">
              {result.eliminations[0]?.reason ??
                "Current market regime did not pass your Stage 1 filter."}
            </p>
          </div>
        ) : sortedCandidates.length === 0 ? (
          <div className="rounded-lg border border-dashed border-subtle p-6 text-center text-xs text-ink-muted">
            0 candidates survived Stage {activeStage}. Loosen one of the filters shown in the Eliminated strip above.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[780px] text-left text-xs">
              <thead>
                <tr className="border-b border-subtle text-[10px] font-bold uppercase tracking-wider text-ink-muted">
                  <th className="py-2 pr-3">
                    <button type="button" onClick={() => handleSort("symbol")} className="inline-flex items-center gap-1 uppercase hover:text-ink-primary">
                      Symbol {renderSortIcon("symbol")}
                    </button>
                  </th>
                  <th className="py-2 px-2 text-right">
                    <button type="button" onClick={() => handleSort("price")} className="inline-flex items-center gap-1 uppercase hover:text-ink-primary">
                      Price {renderSortIcon("price")}
                    </button>
                  </th>
                  <th className="py-2 px-2 text-right">
                    <button type="button" onClick={() => handleSort("ret_20d_pct")} className="inline-flex items-center gap-1 uppercase hover:text-ink-primary">
                      20D % {renderSortIcon("ret_20d_pct")}
                    </button>
                  </th>
                  <th className="py-2 px-2">EMA State</th>
                  <th className="py-2 px-2 text-right">
                    <button type="button" onClick={() => handleSort("adx")} className="inline-flex items-center gap-1 uppercase hover:text-ink-primary">
                      ADX {renderSortIcon("adx")}
                    </button>
                  </th>
                  <th className="py-2 px-2 text-right">
                    <button type="button" onClick={() => handleSort("rsi")} className="inline-flex items-center gap-1 uppercase hover:text-ink-primary">
                      RSI {renderSortIcon("rsi")}
                    </button>
                  </th>
                  <th className="py-2 px-2 text-right">
                    <button type="button" onClick={() => handleSort("rvol")} className="inline-flex items-center gap-1 uppercase hover:text-ink-primary">
                      RVOL {renderSortIcon("rvol")}
                    </button>
                  </th>
                  <th className="py-2 px-2 text-right">
                    <button type="button" onClick={() => handleSort("score")} className="inline-flex items-center gap-1 uppercase hover:text-ink-primary">
                      Score {renderSortIcon("score")}
                    </button>
                  </th>
                  <th className="py-2 pl-2">Flags</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-subtle/70">
                {sortedCandidates.map((c) => (
                  <tr key={c.symbol} className="hover:bg-elevated/40">
                    <td className="py-2 pr-3">
                      <div className="flex items-center gap-1">
                        <Link
                          href={`/chart?symbol=${encodeURIComponent(c.symbol)}&exchange=NSE`}
                          className="font-mono font-bold text-brand hover:underline"
                        >
                          {c.symbol}
                        </Link>
                        <CopyTickerButton symbol={c.symbol} />
                      </div>
                      <div className="text-[10px] text-ink-muted">{c.sector}</div>
                    </td>
                    <td className="num-mono py-2 px-2 text-right text-ink-primary">
                      {formatINR(c.price)}
                    </td>
                    <td
                      className={cn(
                        "num-mono py-2 px-2 text-right font-semibold",
                        c.ret_20d_pct >= 0 ? "text-bull" : "text-bear"
                      )}
                    >
                      {c.ret_20d_pct >= 0 ? "+" : ""}
                      {c.ret_20d_pct.toFixed(1)}%
                    </td>
                    <td className="py-2 px-2 text-[10.5px] text-ink-secondary">
                      <div>{c.ema_alignment.split(" ")[0]}</div>
                      <div className="text-[10px] text-ink-muted">{c.ema_slope}</div>
                    </td>
                    <td className="num-mono py-2 px-2 text-right text-ink-secondary">
                      {c.adx.toFixed(1)}
                    </td>
                    <td className="num-mono py-2 px-2 text-right text-ink-secondary">
                      {c.rsi.toFixed(1)}
                    </td>
                    <td className="num-mono py-2 px-2 text-right font-semibold text-ink-primary">
                      {c.rvol.toFixed(2)}×
                    </td>
                    <td className="num-mono py-2 px-2 text-right font-bold text-brand">
                      {c.score.toFixed(0)}
                    </td>
                    <td className="py-2 pl-2">
                      <div className="flex flex-wrap gap-1">
                        {c.vol_dry_up === "Present" && (
                          <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[9.5px] font-semibold text-bull">
                            Dry-Up
                          </span>
                        )}
                        <span className="rounded bg-elevated px-1.5 py-0.5 text-[9.5px] text-ink-muted">
                          {c.flags[0]}
                        </span>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
