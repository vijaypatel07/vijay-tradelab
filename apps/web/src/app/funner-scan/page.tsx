"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ChevronDown,
  ChevronRight,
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

interface DropdownDef {
  key: string;
  label: string;
  options: string[];
}

const STAGE_DEFS: Array<{
  id: FunnelStageKey;
  title: string;
  subtitle: string;
  filters: DropdownDef[];
}> = [
  {
    id: "stage1",
    title: "Stage 1 · Market Regime Gate",
    subtitle: "Blocks longs when market gate fails",
    filters: [
      { key: "regime", label: "Market Regime", options: ["Bullish", "Neutral", "Bearish"] },
      { key: "vix_zone", label: "India VIX Zone", options: ["Low (<15)", "Moderate (15–25)", "High (>25)"] },
      { key: "breadth", label: "Market Breadth", options: ["Strong (>60%)", "Moderate (40–60%)", "Weak (<40%)"] },
      { key: "action", label: "Regime Action", options: ["Allow Long", "Allow Short", "No New Positions"] },
    ],
  },
  {
    id: "stage2",
    title: "Stage 2 · Sector Selection",
    subtitle: "Rotation score, quadrant & RS",
    filters: [
      { key: "rotation_score", label: "Sector Rotation Score", options: ["Strong In (≥65)", "In (50–65)", "Neutral (35–50)", "Out (<35)"] },
      { key: "quadrant", label: "Rotation Quadrant", options: ["Leading", "Improving", "Weakening", "Lagging"] },
      { key: "rs_vs_nifty", label: "Sector RS vs Nifty", options: ["Positive", "Negative"] },
    ],
  },
  {
    id: "stage3",
    title: "Stage 3 · Trend & Structure",
    subtitle: "EMA stack, ADX, RSI & Mansfield RS",
    filters: [
      { key: "ema_alignment", label: "EMA Alignment", options: ["Fully Aligned (20>50>100)", "Developing (20>50, 50≈100)", "Not Aligned"] },
      { key: "price_vs_ema", label: "Price vs EMA", options: ["Above all", "Above 20 only", "Below all"] },
      { key: "ema_slope", label: "EMA Slope", options: ["All Up", "20&50 Up", "Flat", "Down"] },
      { key: "adx", label: "ADX(14)", options: ["Strong (≥25)", "Moderate (20–25)", "Weak (<20)"] },
      { key: "rsi_zone", label: "RSI(14) Zone", options: ["Bullish (50–70)", "Overbought (>70)", "Weak (<50)"] },
      { key: "rs_vs_nifty", label: "RS vs Nifty", options: ["Positive", "Negative"] },
      { key: "prox_52w", label: "52W High Proximity", options: ["Within 5%", "5–15%", ">15% away"] },
    ],
  },
  {
    id: "stage4",
    title: "Stage 4 · Participation Quality",
    subtitle: "RVOL, volume trend & dry-up",
    filters: [
      { key: "rvol", label: "RVOL (20D)", options: ["≥2.0x", "1.5–2.0x", "1.0–1.5x", "<1.0x"] },
      { key: "vol_trend", label: "Volume Trend", options: ["Rising", "Flat", "Falling"] },
      { key: "turnover", label: "Turnover (20D Avg)", options: ["≥₹10 Cr", "₹5–10 Cr", "₹1–5 Cr", "<₹1 Cr"] },
      { key: "vol_dry_up", label: "Volume Dry-Up (in base)", options: ["Present", "Absent"] },
    ],
  },
  {
    id: "stage5",
    title: "Stage 5 · Catalyst & Flags",
    subtitle: "Annotation layer (never hides missing data)",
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

export default function FunnerScanPage() {
  const [filters, setFilters] = useState<Record<string, Record<string, string[]>>>(() =>
    buildAnyFilters()
  );
  const [mode, setMode] = useState<"strict" | "weighted">("strict");
  const [openStages, setOpenStages] = useState<Record<string, boolean>>({
    stage1: true,
    stage2: false,
    stage3: true,
    stage4: true,
    stage5: false,
  });
  const [loading, setLoading] = useState(false);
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

  async function runScan(overrideFilters?: Record<string, Record<string, string[]>>) {
    setLoading(true);
    setError(null);
    try {
      const res = await quantApi.runFunnerScan({
        mode,
        filters: overrideFilters ?? filters,
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Funner Scan failed.");
    } finally {
      setLoading(false);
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
    const list = result?.candidates ?? [];
    const dir = sortDir === "asc" ? 1 : -1;
    return [...list].sort((a, b) => {
      if (sortKey === "symbol") return a.symbol.localeCompare(b.symbol) * dir;
      return (a[sortKey] - b[sortKey]) * dir;
    });
  }, [result?.candidates, sortKey, sortDir]);

  const counts = result?.funnel_counts;
  const maxFunnel = Math.max(1, counts?.universe ?? 1);

  return (
    <div className="space-y-3">
      {/* Top Bar */}
      <div className="panel flex flex-wrap items-center justify-between gap-3 px-4 py-3">
        <div>
          <div className="flex items-center gap-2">
            <Filter className="h-4 w-4 text-brand" />
            <h1 className="text-base font-extrabold text-ink-primary">
              Funner Scan
            </h1>
            <HelpTipTrigger
              title="Funner Scan — 5-Stage Funnel"
              body="Narrows liquid NSE stocks through 5 stages: (1) Market Regime Gate, (2) Sector Selection, (3) Trend & Structure, (4) Participation Quality, (5) Catalyst Flags. 'Any' skips a filter; 'All' explicitly allows every option. Strict mode = hard AND pass/fail. Weighted mode = 0–100 score (Trend 30, RS 20, Participation 25, Breakout 15, Momentum 10)."
              ariaLabel="About Funner Scan"
            />
          </div>
          <p className="text-[11px] text-ink-muted">
            Multi-layer shortlist funnel for manual chart review · not an automatic buy/sell generator
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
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
              void runScan(SWING_PRESET);
            }}
            className="rounded-md border border-subtle bg-elevated px-2.5 py-1.5 text-[11px] font-semibold text-ink-secondary hover:border-brand/50 hover:text-brand"
          >
            Swing Preset
          </button>
          <button
            type="button"
            onClick={() => {
              setFilters(POSITIONAL_PRESET);
              void runScan(POSITIONAL_PRESET);
            }}
            className="rounded-md border border-subtle bg-elevated px-2.5 py-1.5 text-[11px] font-semibold text-ink-secondary hover:border-brand/50 hover:text-brand"
          >
            Positional Preset
          </button>
          <button
            type="button"
            onClick={() => setFilters(buildAnyFilters())}
            className="inline-flex items-center gap-1 rounded-md border border-subtle bg-elevated px-2.5 py-1.5 text-[11px] font-semibold text-ink-muted hover:text-ink-primary"
          >
            <RotateCcw className="h-3 w-3" /> Reset
          </button>
          <button
            type="button"
            disabled={loading}
            onClick={() => void runScan()}
            className="inline-flex items-center gap-1.5 rounded-md bg-brand px-3.5 py-1.5 text-xs font-bold text-white hover:opacity-90 disabled:opacity-60"
          >
            {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
            Run Scan
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-md border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-bear">
          {error}
        </div>
      )}

      {/* 3-Column Funnel Layout */}
      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[290px_minmax(0,1fr)_260px]">
        {/* LEFT: 5 Collapsible Stage Filter Panels */}
        <aside className="space-y-2">
          {STAGE_DEFS.map((stage) => {
            const isOpen = Boolean(openStages[stage.id]);
            return (
              <div key={stage.id} className="panel overflow-hidden">
                <button
                  type="button"
                  onClick={() =>
                    setOpenStages((p) => ({ ...p, [stage.id]: !p[stage.id] }))
                  }
                  className="flex w-full items-center justify-between px-3 py-2.5 text-left transition hover:bg-elevated/60"
                >
                  <div>
                    <div className="text-xs font-bold text-ink-primary">
                      {stage.title}
                    </div>
                    <div className="text-[10px] text-ink-muted">{stage.subtitle}</div>
                  </div>
                  {isOpen ? (
                    <ChevronDown className="h-4 w-4 text-ink-muted" />
                  ) : (
                    <ChevronRight className="h-4 w-4 text-ink-muted" />
                  )}
                </button>
                {isOpen && (
                  <div className="space-y-2 border-t border-subtle px-3 py-2.5">
                    {stage.filters.map((f) => {
                      const curVal = filters[stage.id]?.[f.key]?.[0] ?? "Any";
                      return (
                        <label
                          key={f.key}
                          className="block space-y-1 text-[10px] font-semibold uppercase tracking-wider text-ink-muted"
                        >
                          <span>{f.label}</span>
                          <select
                            value={curVal}
                            onChange={(e) => setFilterVal(stage.id, f.key, e.target.value)}
                            className="input-terminal w-full px-2 py-1.5 text-xs normal-case"
                          >
                            <option value="Any">Any (skip filter)</option>
                            <option value="All">All (every option)</option>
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
                )}
              </div>
            );
          })}
        </aside>

        {/* CENTER: Sortable Candidate Table */}
        <section className="panel min-w-0 overflow-hidden p-3.5">
          <div className="mb-2.5 flex items-center justify-between gap-2">
            <h2 className="text-xs font-bold uppercase tracking-wider text-ink-primary">
              Shortlist Candidates ({sortedCandidates.length})
            </h2>
            {result?.stage1_status && (
              <span className="rounded border border-subtle bg-elevated px-2 py-0.5 font-mono text-[10px] font-semibold text-ink-secondary">
                Nifty Regime: {result.stage1_status.regime} · {result.stage1_status.nifty_ret_20d_pct >= 0 ? "+" : ""}
                {result.stage1_status.nifty_ret_20d_pct}% (20D)
              </span>
            )}
          </div>

          {!result ? (
            <div className="flex min-h-[280px] flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-subtle p-6 text-center text-xs text-ink-muted">
              <Filter className="h-5 w-5 text-brand" />
              <span>
                Configure your 5-stage funnel filters (or choose a preset) and click{" "}
                <strong className="text-ink-primary">Run Scan</strong>.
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
              0 candidates survived all selected filters. Check the elimination panel on the right to see which filter removed the most stocks.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[740px] text-left text-xs">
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

        {/* RIGHT: Funnel Survival Summary & Per-Filter Eliminations */}
        <aside className="space-y-3">
          <div className="panel space-y-2.5 p-3.5">
            <h3 className="text-xs font-bold uppercase tracking-wider text-ink-primary">
              Funnel Summary
            </h3>
            {[
              { label: "Universe", count: counts?.universe ?? 0 },
              { label: "Stage 1 · Regime", count: counts?.stage1 ?? 0 },
              { label: "Stage 2 · Sectors", count: counts?.stage2 ?? 0 },
              { label: "Stage 3 · Trend", count: counts?.stage3 ?? 0 },
              { label: "Stage 4 · Volume", count: counts?.stage4 ?? 0 },
              { label: "Stage 5 · Final", count: counts?.stage5 ?? 0 },
            ].map((row) => {
              const pct = result ? Math.min(100, (row.count / maxFunnel) * 100) : 0;
              return (
                <div key={row.label} className="space-y-1 text-[11px]">
                  <div className="flex justify-between">
                    <span className="text-ink-secondary">{row.label}</span>
                    <span className="num-mono font-bold text-ink-primary">
                      {result ? row.count : "—"}
                    </span>
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-elevated">
                    <div
                      className="h-full rounded-full bg-brand transition-all duration-300"
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>

          <div className="panel space-y-2 p-3.5">
            <h3 className="text-xs font-bold uppercase tracking-wider text-ink-primary">
              Filter Eliminations
            </h3>
            {!result ? (
              <p className="text-[11px] text-ink-muted">
                Run a scan to inspect exact per-filter elimination counts.
              </p>
            ) : result.eliminations.length === 0 ? (
              <p className="text-[11px] text-bull">No stocks eliminated by active filters.</p>
            ) : (
              <div className="space-y-1.5 text-[11px]">
                {result.eliminations.map((el, i) => (
                  <div
                    key={`${el.stage}-${el.filter}-${i}`}
                    className="flex items-center justify-between gap-2 rounded border border-subtle bg-elevated/40 px-2 py-1.5"
                  >
                    <div className="min-w-0">
                      <div className="text-[9.5px] font-bold uppercase text-ink-muted">
                        {el.stage}
                      </div>
                      <div className="truncate text-ink-secondary">{el.filter}</div>
                    </div>
                    <span className="num-mono shrink-0 font-bold text-bear">
                      −{el.removed}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}
