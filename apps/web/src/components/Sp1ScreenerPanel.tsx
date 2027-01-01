"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ArrowUpDown,
  ChevronDown,
  ChevronUp,
  LineChart,
  Loader2,
  Play,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Sparkles,
  Square,
  TrendingUp,
} from "lucide-react";
import { CopyTickerButton } from "@/components/CopyTickerButton";
import { ErrorBanner } from "@/components/ErrorBanner";
import { StockAIReport } from "@/components/StockAIReport";
import { StockMetricsBadges } from "@/components/StockMetricsBadges";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatINR } from "@/lib/format";
import type {
  Exchange,
  Sp1ScreenerHit,
  Sp1ScreenerMode,
  Sp1UniverseId,
} from "@/types/api";

const UNIVERSE_OPTIONS: Array<{ id: Sp1UniverseId; label: string }> = [
  { id: "nifty500", label: "Nifty 500" },
  { id: "total_market_750", label: "Nifty Total Market (750)" },
  { id: "smallcap_250", label: "Nifty Smallcap 250" },
  { id: "smallcap_500", label: "Nifty Smallcap 500" },
  { id: "microcap_250", label: "Nifty Microcap 250" },
  { id: "all_nse_eq", label: "All NSE Equity (EQ)" },
];

type SortKey =
  | "symbol"
  | "cap_tier"
  | "primary_horizon"
  | "score"
  | "close"
  | "entry"
  | "stop_loss"
  | "target_1"
  | "target_2"
  | "rel_volume"
  | "rsi14"
  | "rs_50d";

type SortDir = "asc" | "desc";

const TEXT_SORT_KEYS: SortKey[] = ["symbol", "cap_tier", "primary_horizon"];

function compareNullable(
  a: number | null | undefined,
  b: number | null | undefined,
  dir: SortDir
): number {
  const av = a ?? null;
  const bv = b ?? null;
  if (av === null && bv === null) return 0;
  if (av === null) return 1; // nulls always last
  if (bv === null) return -1;
  return dir === "asc" ? av - bv : bv - av;
}

function horizonBadgeClass(h: Sp1ScreenerHit["primary_horizon"]): string {
  if (h === "BOTH") {
    return "border-emerald-500/40 bg-emerald-500/15 text-bull";
  }
  if (h === "POSITIONAL") {
    return "border-sky-500/40 bg-sky-500/15 text-sky-700 dark:text-sky-300";
  }
  return "border-amber-500/40 bg-amber-500/15 text-warn";
}

function capTierBadgeClass(tier: string): string {
  if (tier === "Microcap 250") {
    return "border-purple-500/40 bg-purple-500/10 text-purple-700 dark:text-purple-300";
  }
  if (tier === "Smallcap 250") {
    return "border-amber-500/40 bg-amber-500/10 text-warn";
  }
  if (tier === "NSE EQ") {
    return "border-slate-500/40 bg-slate-500/10 text-ink-secondary";
  }
  return "border-subtle bg-elevated text-ink-secondary";
}

interface ScanSummary {
  asOfSession: string | null;
  universeLabel: string;
  minScore: number;
  totalSymbols: number;
  scannedCount: number;
  prefilterPassed: number;
  filteredOutPrice: number;
  filteredOutTurnover: number;
  filteredOutCircuit: number;
  swingBuyCount: number;
  positionalBuyCount: number;
  bothBuyCount: number;
  dataSource: string;
}

export function Sp1ScreenerPanel() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialSym = (searchParams.get("symbol") || "").trim().toUpperCase();
  const initialExch: Exchange = searchParams.get("exchange") === "BSE" ? "BSE" : "NSE";

  const [universe, setUniverse] = useState<Sp1UniverseId>("nifty500");
  const [mode, setMode] = useState<Sp1ScreenerMode>("both");
  const [minScore, setMinScore] = useState<number>(70);
  const [minScoreDraft, setMinScoreDraft] = useState<string>("70");

  // Collapsible Liquidity & Quality Guardrails (collapsed by default)
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [enableTurnoverFilter, setEnableTurnoverFilter] = useState(true);
  const [minTurnoverCr, setMinTurnoverCr] = useState<string>("2");
  const [enablePriceFilter, setEnablePriceFilter] = useState(true);
  const [minPrice, setMinPrice] = useState<string>("20");
  const [excludeCircuitLocked, setExcludeCircuitLocked] = useState(true);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const [summary, setSummary] = useState<ScanSummary | null>(null);
  const [hits, setHits] = useState<Sp1ScreenerHit[]>([]);
  const [hasScanned, setHasScanned] = useState(false);

  const [filterText, setFilterText] = useState("");
  const [sectorFilter, setSectorFilter] = useState("ALL");
  const [sortKey, setSortKey] = useState<SortKey>("score");
  const [sortDir, setSortDir] = useState<SortDir>("desc");

  const toggleSort = useCallback(
    (key: SortKey) => {
      if (key === sortKey) {
        setSortDir((d) => (d === "asc" ? "desc" : "asc"));
      } else {
        setSortKey(key);
        setSortDir(TEXT_SORT_KEYS.includes(key) ? "asc" : "desc");
      }
    },
    [sortKey]
  );

  const [selectedSymbol, setSelectedSymbol] = useState<string>(initialSym);
  const [selectedExchange, setSelectedExchange] = useState<Exchange>(initialExch);
  const [manualSymbol, setManualSymbol] = useState<string>(initialSym);
  const detailRef = useRef<HTMLDivElement>(null);
  const cancelRef = useRef(false);

  const selectedUniverseLabel =
    UNIVERSE_OPTIONS.find((u) => u.id === universe)?.label ?? "Nifty 500";

  function clampMinScore(raw: string): number {
    const trimmed = raw.trim();
    if (!trimmed) return 50;
    const parsed = Number(trimmed);
    if (!Number.isFinite(parsed) || parsed < 50) return 50;
    if (parsed > 100) return 100;
    return Math.round(parsed);
  }

  function handleMinScoreBlur() {
    const clamped = clampMinScore(minScoreDraft);
    setMinScore(clamped);
    setMinScoreDraft(String(clamped));
  }

  const runScreener = useCallback(async () => {
    const effectiveMinScore = clampMinScore(minScoreDraft);
    setMinScore(effectiveMinScore);
    setMinScoreDraft(String(effectiveMinScore));

    cancelRef.current = false;
    setLoading(true);
    setError(null);
    setHits([]);
    setSummary(null);
    setProgress({ done: 0, total: 0 });
    setHasScanned(true);

    const effTurnover = enableTurnoverFilter ? Math.max(0, Number(minTurnoverCr) || 0) : null;
    const effPrice = enablePriceFilter ? Math.max(0, Number(minPrice) || 0) : null;
    const batchSize = universe === "all_nse_eq" ? 120 : 150;

    let offset = 0;
    let totalSymbols = 0;
    const collectedMap = new Map<string, Sp1ScreenerHit>();
    let agg: ScanSummary = {
      asOfSession: null,
      universeLabel: selectedUniverseLabel,
      minScore: effectiveMinScore,
      totalSymbols: 0,
      scannedCount: 0,
      prefilterPassed: 0,
      filteredOutPrice: 0,
      filteredOutTurnover: 0,
      filteredOutCircuit: 0,
      swingBuyCount: 0,
      positionalBuyCount: 0,
      bothBuyCount: 0,
      dataSource: "",
    };

    try {
      while (!cancelRef.current) {
        const res = await quantApi.runSp1Screener({
          mode,
          universe,
          min_score: effectiveMinScore,
          limit: 500,
          min_turnover_cr: effTurnover,
          min_price: effPrice,
          exclude_circuit_locked: excludeCircuitLocked,
          offset,
          batch_size: batchSize,
        });

        totalSymbols = res.total_symbols || res.universe_size || 0;
        const done = Math.min(totalSymbols, offset + (res.batch_scanned || 0));
        setProgress({ done, total: totalSymbols });

        for (const item of res.items) {
          collectedMap.set(item.symbol, item);
        }

        agg = {
          asOfSession: agg.asOfSession || res.as_of_session || null,
          universeLabel: res.universe_label || selectedUniverseLabel,
          minScore: effectiveMinScore,
          totalSymbols,
          scannedCount: agg.scannedCount + (res.scanned_count || 0),
          prefilterPassed: agg.prefilterPassed + (res.prefilter_passed || 0),
          filteredOutPrice: agg.filteredOutPrice + (res.filtered_out_price || 0),
          filteredOutTurnover: agg.filteredOutTurnover + (res.filtered_out_turnover || 0),
          filteredOutCircuit: agg.filteredOutCircuit + (res.filtered_out_circuit || 0),
          swingBuyCount: agg.swingBuyCount + (res.swing_buy_count || 0),
          positionalBuyCount: agg.positionalBuyCount + (res.positional_buy_count || 0),
          bothBuyCount: agg.bothBuyCount + (res.both_buy_count || 0),
          dataSource: res.data_source || agg.dataSource,
        };

        setHits(Array.from(collectedMap.values()));
        setSummary({ ...agg });

        if (!res.has_more || (res.batch_scanned || 0) === 0) {
          break;
        }
        offset += batchSize;
      }
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [
    mode,
    universe,
    minScoreDraft,
    enableTurnoverFilter,
    minTurnoverCr,
    enablePriceFilter,
    minPrice,
    excludeCircuitLocked,
    selectedUniverseLabel,
  ]);

  useEffect(() => {
    if (initialSym) {
      setSelectedSymbol(initialSym);
      setManualSymbol(initialSym);
      setSelectedExchange(initialExch);
    }
  }, [initialSym, initialExch]);

  const selectStock = useCallback(
    (sym: string, exch: Exchange = "NSE") => {
      const clean = sym.trim().toUpperCase().replace(/\.(NS|BO)$/i, "");
      if (!clean) return;
      setSelectedSymbol(clean);
      setSelectedExchange(exch);
      setManualSymbol(clean);
      router.replace(`/sp1?symbol=${encodeURIComponent(clean)}&exchange=${exch}`, {
        scroll: false,
      });
      requestAnimationFrame(() => {
        detailRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    },
    [router]
  );

  const sectors = useMemo(() => {
    const s = new Set<string>();
    for (const item of hits) {
      if (item.industry) s.add(item.industry);
    }
    return ["ALL", ...Array.from(s).sort()];
  }, [hits]);

  const filteredItems = useMemo(() => {
    const q = filterText.trim().toLowerCase();
    const list = hits.filter((item) => {
      if (sectorFilter !== "ALL" && item.industry !== sectorFilter) return false;
      if (!q) return true;
      return (
        item.symbol.toLowerCase().includes(q) ||
        item.company_name.toLowerCase().includes(q) ||
        item.industry.toLowerCase().includes(q) ||
        (item.cap_tier || "").toLowerCase().includes(q)
      );
    });

    const numericValue = (item: Sp1ScreenerHit): number | null | undefined => {
      switch (sortKey) {
        case "score":
          if (mode === "swing") return item.swing_score;
          if (mode === "positional") return item.positional_score;
          return item.best_score;
        case "close":
          return item.last_price;
        case "entry":
          return (item.entry_low + item.entry_high) / 2;
        case "stop_loss":
          return item.stop_loss;
        case "target_1":
          return item.target_1;
        case "target_2":
          return item.target_2;
        case "rel_volume":
          return item.rel_volume;
        case "rsi14":
          return item.rsi14;
        case "rs_50d":
          return item.rs_vs_nifty_50d_pct;
        default:
          return null;
      }
    };

    const stringValue = (item: Sp1ScreenerHit): string => {
      switch (sortKey) {
        case "symbol":
          return item.symbol;
        case "cap_tier":
          return item.cap_tier || "";
        case "primary_horizon":
          return item.primary_horizon || "";
        default:
          return "";
      }
    };

    return [...list].sort((a, b) => {
      let base: number;
      if (TEXT_SORT_KEYS.includes(sortKey)) {
        const av = stringValue(a);
        const bv = stringValue(b);
        base = sortDir === "asc" ? av.localeCompare(bv) : bv.localeCompare(av);
      } else {
        base = compareNullable(numericValue(a), numericValue(b), sortDir);
      }
      return base || a.symbol.localeCompare(b.symbol);
    });
  }, [hits, filterText, sectorFilter, sortKey, sortDir, mode]);

  const selectedHit = useMemo(
    () => hits.find((x) => x.symbol === selectedSymbol) ?? null,
    [hits, selectedSymbol]
  );

  const progressPct =
    progress && progress.total > 0
      ? Math.min(100, Math.round((progress.done / progress.total) * 100))
      : 0;

  const sortHeader = (
    label: string,
    key: SortKey,
    align: "left" | "right",
    padding: string
  ) => {
    const active = sortKey === key;
    return (
      <th
        className={cn("py-2", padding)}
        aria-sort={active ? (sortDir === "asc" ? "ascending" : "descending") : "none"}
      >
        <button
          type="button"
          onClick={() => toggleSort(key)}
          aria-label={`Sort by ${label}`}
          className={cn(
            "inline-flex items-center gap-1 uppercase transition hover:text-ink-primary",
            active && "text-brand",
            align === "right" && "w-full justify-end"
          )}
        >
          <span>{label}</span>
          {active ? (
            sortDir === "asc" ? (
              <ChevronUp className="h-3 w-3 shrink-0" />
            ) : (
              <ChevronDown className="h-3 w-3 shrink-0" />
            )
          ) : (
            <ArrowUpDown className="h-2.5 w-2.5 shrink-0 opacity-40" />
          )}
        </button>
      </th>
    );
  };

  return (
    <div className="space-y-3">
      {/* Header & Screener Controls */}
      <div className="panel p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-brand" />
              <span className="ph-kicker">Swing &amp; Positional · NSE</span>
            </div>
            <div className="mt-1">
              <h1 className="text-lg font-extrabold tracking-tight text-ink-primary">
                S&amp;P1 · AI Stock Analyst Screener
              </h1>
            </div>
            <p className="mt-0.5 text-xs text-ink-muted">
              Scan <span className="font-semibold text-ink-secondary">{selectedUniverseLabel}</span> for S&amp;P1 BUY signals (Swing &amp; Positional). Click any stock to load its complete live info &amp; AI report.
            </p>
          </div>

          <div className="inline-flex rounded border border-subtle bg-elevated p-0.5 text-[11px] font-semibold">
            <Link
              href={`/sp1${selectedSymbol ? `?symbol=${encodeURIComponent(selectedSymbol)}&exchange=${selectedExchange}` : ""}`}
              className="rounded bg-brand px-2.5 py-1 text-white"
            >
              S&amp;P1
            </Link>
            <Link
              href={`/sp2${selectedSymbol ? `?symbol=${encodeURIComponent(selectedSymbol)}&exchange=${selectedExchange}` : ""}`}
              className="rounded px-2.5 py-1 text-ink-secondary hover:text-ink-primary"
            >
              S&amp;P2
            </Link>
          </div>
        </div>

        <div className="flex flex-wrap items-end justify-between gap-3 border-t border-subtle pt-3">
          <div className="flex flex-wrap items-end gap-2.5">
            {/* Universe Selector */}
            <div>
              <label
                htmlFor="sp1-universe"
                className="mb-1 block text-[10px] font-semibold uppercase tracking-wider text-ink-muted"
              >
                Universe
              </label>
              <select
                id="sp1-universe"
                value={universe}
                disabled={loading}
                onChange={(e) => setUniverse(e.target.value as Sp1UniverseId)}
                className="input-terminal py-1.5 pl-2.5 pr-7 text-xs font-semibold"
              >
                {UNIVERSE_OPTIONS.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.label}
                  </option>
                ))}
              </select>
            </div>

            {/* Horizon */}
            <div>
              <label className="mb-1 block text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                Horizon
              </label>
              <div className="inline-flex rounded-md border border-subtle bg-elevated p-0.5 text-xs font-semibold">
                {(
                  [
                    ["both", "Both"],
                    ["positional", "Positional"],
                    ["swing", "Swing"],
                  ] as Array<[Sp1ScreenerMode, string]>
                ).map(([val, lbl]) => (
                  <button
                    key={val}
                    type="button"
                    disabled={loading}
                    onClick={() => setMode(val)}
                    className={cn(
                      "rounded px-3 py-1 transition",
                      mode === val
                        ? "bg-brand text-white"
                        : "text-ink-secondary hover:text-ink-primary"
                    )}
                  >
                    {lbl}
                  </button>
                ))}
              </div>
            </div>

            {/* Custom Editable Min Score */}
            <div>
              <div className="mb-1 flex items-center gap-1.5">
                <label
                  htmlFor="sp1-min-score"
                  className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted"
                >
                  Min Score
                </label>
                <span className="text-[9px] text-ink-muted/80">Min 50</span>
              </div>
              <input
                id="sp1-min-score"
                type="number"
                min={50}
                max={100}
                step={1}
                value={minScoreDraft}
                onChange={(e) => {
                  const val = e.target.value;
                  setMinScoreDraft(val);
                  const num = Number(val);
                  if (val !== "" && Number.isFinite(num) && num >= 50 && num <= 100) {
                    setMinScore(Math.round(num));
                  }
                }}
                onBlur={handleMinScoreBlur}
                className="input-terminal w-20 py-1.5 font-mono text-xs"
              />
            </div>

            {/* Run / Stop Buttons */}
            {loading ? (
              <button
                type="button"
                onClick={() => {
                  cancelRef.current = true;
                }}
                className="inline-flex items-center gap-1.5 rounded-md border border-rose-500/50 bg-rose-500/15 px-3.5 py-1.5 text-xs font-bold text-bear hover:bg-rose-500/25"
              >
                <Square className="h-3.5 w-3.5" />
                Stop Scan
              </button>
            ) : (
              <button
                type="button"
                onClick={() => void runScreener()}
                className="inline-flex items-center gap-1.5 rounded-md bg-brand px-4 py-1.5 text-xs font-bold text-white transition hover:bg-[#175BB5]"
              >
                {hasScanned ? (
                  <RefreshCw className="h-3.5 w-3.5" />
                ) : (
                  <Play className="h-3.5 w-3.5" />
                )}
                {hasScanned ? "Re-run Screener" : "Run Screener"}
              </button>
            )}

            {/* Collapsible Filters Toggle */}
            <button
              type="button"
              onClick={() => setFiltersOpen((v) => !v)}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs font-medium transition",
                filtersOpen
                  ? "border-brand/50 bg-brand/15 text-brand"
                  : "border-subtle bg-elevated text-ink-secondary hover:text-ink-primary"
              )}
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              Filters
              {filtersOpen ? (
                <ChevronUp className="h-3.5 w-3.5" />
              ) : (
                <ChevronDown className="h-3.5 w-3.5" />
              )}
            </button>
          </div>

          {/* Direct single-stock lookup */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (manualSymbol.trim()) selectStock(manualSymbol, "NSE");
            }}
            className="flex items-center gap-1.5"
          >
            <div className="relative">
              <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted" />
              <input
                type="text"
                value={manualSymbol}
                onChange={(e) => setManualSymbol(e.target.value.toUpperCase())}
                placeholder="Inspect symbol..."
                aria-label="Inspect stock symbol"
                className="input-terminal w-36 py-1.5 pl-7 pr-2 font-mono text-xs"
              />
            </div>
            <button
              type="submit"
              className="rounded border border-brand/50 bg-brand/15 px-3 py-1.5 text-xs font-semibold text-brand hover:bg-brand/25"
            >
              Open Info
            </button>
          </form>
        </div>

        {/* Collapsible Liquidity & Quality Guardrails */}
        {filtersOpen && (
          <div className="grid grid-cols-1 gap-3 rounded-lg border border-subtle bg-elevated/50 p-3 text-xs sm:grid-cols-3">
            <div className="flex items-center justify-between gap-2">
              <label className="flex items-center gap-2 text-ink-secondary">
                <input
                  type="checkbox"
                  checked={enableTurnoverFilter}
                  onChange={(e) => setEnableTurnoverFilter(e.target.checked)}
                  className="accent-emerald-500"
                />
                <span>Min 20D Avg Turnover (₹ Cr)</span>
              </label>
              <input
                type="number"
                min={0}
                step={0.5}
                disabled={!enableTurnoverFilter}
                value={minTurnoverCr}
                onChange={(e) => setMinTurnoverCr(e.target.value)}
                className="input-terminal w-16 py-1 font-mono text-xs disabled:opacity-40"
              />
            </div>

            <div className="flex items-center justify-between gap-2">
              <label className="flex items-center gap-2 text-ink-secondary">
                <input
                  type="checkbox"
                  checked={enablePriceFilter}
                  onChange={(e) => setEnablePriceFilter(e.target.checked)}
                  className="accent-emerald-500"
                />
                <span>Min Stock Price (₹)</span>
              </label>
              <input
                type="number"
                min={0}
                step={5}
                disabled={!enablePriceFilter}
                value={minPrice}
                onChange={(e) => setMinPrice(e.target.value)}
                className="input-terminal w-16 py-1 font-mono text-xs disabled:opacity-40"
              />
            </div>

            <label className="flex items-center gap-2 text-ink-secondary">
              <input
                type="checkbox"
                checked={excludeCircuitLocked}
                onChange={(e) => setExcludeCircuitLocked(e.target.checked)}
                className="accent-emerald-500"
              />
              <span>Exclude 2% / 5% circuit-locked stocks</span>
            </label>
          </div>
        )}

        {/* Live Scan Progress Bar */}
        {loading && progress && (
          <div className="space-y-1.5 rounded-lg border border-brand/30 bg-brand/5 px-3 py-2 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="flex items-center gap-2 font-medium text-ink-primary">
                <Loader2 className="h-3.5 w-3.5 animate-spin text-brand" />
                {progress.total > 0
                  ? `Scanning ${progress.done.toLocaleString("en-IN")} / ${progress.total.toLocaleString("en-IN")} stocks...`
                  : `Preparing ${selectedUniverseLabel} scan...`}
              </span>
              {progress.total > 0 && (
                <span className="font-mono text-[11px] font-semibold text-brand">
                  {progressPct}%
                </span>
              )}
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-elevated">
              <div
                className="h-full rounded-full bg-brand transition-all duration-300"
                style={{ width: `${progress.total > 0 ? progressPct : 10}%` }}
              />
            </div>
          </div>
        )}
      </div>

      <ErrorBanner error={error} onRetry={() => void runScreener()} />

      {/* Summary KPIs */}
      {summary && (
        <div className="grid grid-cols-2 gap-2 md:grid-cols-5">
          <div className="panel p-3">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
              As Of Session
            </div>
            <div className="mt-1 font-mono text-sm font-bold text-ink-primary">
              {summary.asOfSession || "—"}
            </div>
          </div>
          <div className="panel p-3">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
              Scanned / Passed
            </div>
            <div className="mt-1 font-mono text-sm font-bold text-ink-primary">
              {summary.scannedCount.toLocaleString("en-IN")} /{" "}
              <span className="text-brand">{summary.prefilterPassed.toLocaleString("en-IN")}</span>
            </div>
          </div>
          <div className="panel p-3">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
              BUY Signals
            </div>
            <div className="mt-1 font-mono text-sm font-bold text-bull">
              {hits.length}
            </div>
          </div>
          <div className="panel p-3">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
              Positional / Swing
            </div>
            <div className="mt-1 font-mono text-sm font-bold text-ink-primary">
              {summary.positionalBuyCount} / {summary.swingBuyCount}
            </div>
          </div>
          <div className="panel p-3">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
              Both Horizons
            </div>
            <div className="mt-1 font-mono text-sm font-bold text-brand">
              {summary.bothBuyCount}
            </div>
          </div>
        </div>
      )}

      {/* Results Table */}
      <div className="panel p-3.5 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <TrendingUp className="h-4 w-4 text-bull" />
            <h2 className="text-sm font-bold text-ink-primary">
              BUY Signal Stocks
              {hasScanned ? ` (${filteredItems.length})` : ""}
            </h2>
          </div>

          {hits.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted" />
                <input
                  type="text"
                  value={filterText}
                  onChange={(e) => setFilterText(e.target.value)}
                  placeholder="Filter symbol / sector..."
                  className="input-terminal w-40 py-1 pl-7 pr-2 text-xs"
                />
              </div>
              <select
                aria-label="Sector filter"
                value={sectorFilter}
                onChange={(e) => setSectorFilter(e.target.value)}
                className="input-terminal py-1 pl-2 pr-6 text-xs"
              >
                {sectors.map((sec) => (
                  <option key={sec} value={sec}>
                    {sec === "ALL" ? "All Sectors" : sec}
                  </option>
                ))}
              </select>
              <select
                aria-label="Sort results by"
                value={
                  sortKey === "score"
                    ? "score"
                    : sortKey === "rel_volume"
                      ? "volume_surge"
                      : "custom"
                }
                onChange={(e) => {
                  const val = e.target.value;
                  if (val === "custom") return;
                  setSortKey(val === "volume_surge" ? "rel_volume" : "score");
                  setSortDir("desc");
                }}
                className="input-terminal py-1 pl-2 pr-6 text-xs font-medium"
              >
                <option value="custom" disabled hidden>
                  Sort: Column
                </option>
                <option value="score">Sort: S&amp;P1 Score</option>
                <option value="volume_surge">Sort: Volume Surge</option>
              </select>
            </div>
          )}
        </div>

        {!hasScanned && !loading && (
          <div className="rounded-lg border border-dashed border-subtle p-8 text-center text-xs text-ink-muted">
            Click <span className="font-semibold text-ink-primary">Run Screener</span> to scan{" "}
            <span className="font-semibold text-ink-primary">{selectedUniverseLabel}</span> and list all S&amp;P1 BUY signal stocks (score ≥ {minScore}).
          </div>
        )}

        {hasScanned && !loading && filteredItems.length === 0 && (
          <div className="rounded-lg border border-dashed border-subtle p-6 text-center text-xs text-ink-muted">
            No stocks in <span className="font-semibold text-ink-primary">{summary?.universeLabel || selectedUniverseLabel}</span> matched score ≥ {summary?.minScore ?? minScore} with the active filters.
          </div>
        )}

        {filteredItems.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-subtle text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                  {sortHeader("Stock", "symbol", "left", "pr-3")}
                  {sortHeader("Tier", "cap_tier", "left", "px-2")}
                  {sortHeader("Signal", "primary_horizon", "left", "px-2")}
                  {sortHeader("Score", "score", "right", "px-2")}
                  {sortHeader("Close", "close", "right", "px-2")}
                  {sortHeader("Entry Zone", "entry", "right", "px-2")}
                  {sortHeader("Stop-Loss", "stop_loss", "right", "px-2")}
                  {sortHeader("Target 1", "target_1", "right", "px-2")}
                  {sortHeader("Target 2", "target_2", "right", "px-2")}
                  {sortHeader("Vol Surge", "rel_volume", "right", "px-2")}
                  {sortHeader("RSI(14)", "rsi14", "right", "px-2")}
                  {sortHeader("RS 50d", "rs_50d", "right", "pl-2")}
                </tr>
              </thead>
              <tbody>
                {filteredItems.map((item) => {
                  const isSelected = selectedSymbol === item.symbol;
                  return (
                    <tr
                      key={item.symbol}
                      onClick={() => selectStock(item.symbol, item.exchange)}
                      className={cn(
                        "cursor-pointer border-b border-subtle/60 transition",
                        isSelected ? "bg-brand/15" : "hover:bg-elevated/80"
                      )}
                    >
                      <td className="py-2 pr-3">
                        <div className="flex items-center gap-1">
                          <span className="font-mono font-bold text-ink-primary">
                            {item.symbol}
                          </span>
                          <CopyTickerButton symbol={item.symbol} />
                        </div>
                        <div className="max-w-[190px] truncate text-[10px] text-ink-muted">
                          {item.company_name}
                          {item.industry ? ` · ${item.industry}` : ""}
                        </div>
                      </td>
                      <td className="py-2 px-2">
                        <span
                          className={cn(
                            "inline-flex whitespace-nowrap rounded border px-1.5 py-0.5 text-[9px] font-semibold",
                            capTierBadgeClass(item.cap_tier)
                          )}
                        >
                          {item.cap_tier}
                        </span>
                      </td>
                      <td className="py-2 px-2">
                        <span
                          className={cn(
                            "inline-flex rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase",
                            horizonBadgeClass(item.primary_horizon)
                          )}
                        >
                          {item.primary_horizon}
                        </span>
                      </td>
                      <td className="py-2 px-2 text-right font-mono">
                        <div className="font-bold text-bull">
                          {item.best_score.toFixed(1)}
                        </div>
                        <div className="text-[10px] text-ink-muted">
                          T {item.tech_score.toFixed(0)} · M {item.mood_score.toFixed(0)}
                        </div>
                      </td>
                      <td className="py-2 px-2 text-right font-mono font-semibold text-ink-primary">
                        {formatINR(item.last_price)}
                      </td>
                      <td className="py-2 px-2 text-right font-mono text-ink-secondary">
                        {item.entry_low.toFixed(1)}–{item.entry_high.toFixed(1)}
                      </td>
                      <td className="py-2 px-2 text-right font-mono text-bear">
                        {formatINR(item.stop_loss)}
                      </td>
                      <td className="py-2 px-2 text-right font-mono text-bull">
                        {formatINR(item.target_1)}
                      </td>
                      <td className="py-2 px-2 text-right font-mono text-bull">
                        {formatINR(item.target_2)}
                      </td>
                      <td
                        className={cn(
                          "py-2 px-2 text-right font-mono font-medium",
                          (item.rel_volume ?? 0) >= 1.5 ? "text-bull" : "text-ink-secondary"
                        )}
                      >
                        {item.rel_volume !== null && item.rel_volume !== undefined
                          ? `${item.rel_volume.toFixed(2)}×`
                          : "—"}
                      </td>
                      <td className="py-2 px-2 text-right font-mono text-ink-secondary">
                        {item.rsi14 !== null && item.rsi14 !== undefined ? item.rsi14.toFixed(1) : "—"}
                      </td>
                      <td
                        className={cn(
                          "py-2 pl-2 text-right font-mono font-medium",
                          (item.rs_vs_nifty_50d_pct ?? 0) >= 0 ? "text-bull" : "text-bear"
                        )}
                      >
                        {item.rs_vs_nifty_50d_pct !== null && item.rs_vs_nifty_50d_pct !== undefined
                          ? `${item.rs_vs_nifty_50d_pct >= 0 ? "+" : ""}${item.rs_vs_nifty_50d_pct.toFixed(1)}%`
                          : "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {summary && (
          <p className="pt-1 text-[10px] text-ink-muted">
            {summary.universeLabel}: Stage-1 passed {summary.prefilterPassed.toLocaleString("en-IN")} / {summary.scannedCount.toLocaleString("en-IN")} scanned (filtered out: price={summary.filteredOutPrice}, turnover={summary.filteredOutTurnover}, circuit={summary.filteredOutCircuit}). Source: {summary.dataSource}.
          </p>
        )}
      </div>

      {/* Complete Stock Info Panel */}
      <div ref={detailRef} className="scroll-mt-16 space-y-2">
        {selectedSymbol ? (
          <>
            <div className="panel flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-sm font-bold text-ink-primary">
                  {selectedSymbol}
                </span>
                {selectedHit && (
                  <>
                    <span
                      className={cn(
                        "inline-flex rounded border px-1.5 py-0.5 text-[10px] font-semibold",
                        capTierBadgeClass(selectedHit.cap_tier)
                      )}
                    >
                      {selectedHit.cap_tier}
                    </span>
                    <span
                      className={cn(
                        "inline-flex rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase",
                        horizonBadgeClass(selectedHit.primary_horizon)
                      )}
                    >
                      {selectedHit.primary_horizon} · Score {selectedHit.best_score.toFixed(1)}
                    </span>
                  </>
                )}
                <StockMetricsBadges symbol={selectedSymbol} />
                <span className="text-ink-muted">
                  Complete Live Stock Info &amp; S&amp;P1 Analysis
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <Link
                  href={`/chart?symbol=${encodeURIComponent(selectedSymbol)}&exchange=${selectedExchange}&strategy=sp1`}
                  className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2.5 py-1 font-medium text-ink-secondary hover:border-brand/50 hover:text-brand"
                >
                  <LineChart className="h-3.5 w-3.5" />
                  Open Chart
                </Link>
                <Link
                  href={`/sp2?symbol=${encodeURIComponent(selectedSymbol)}&exchange=${selectedExchange}`}
                  className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2.5 py-1 font-medium text-ink-secondary hover:border-brand/50 hover:text-brand"
                >
                  Check S&amp;P2
                </Link>
                <Link
                  href={`/tools/position-size?symbol=${encodeURIComponent(selectedSymbol)}${selectedHit ? `&entry=${selectedHit.entry_high}&stop=${selectedHit.stop_loss}` : ""}`}
                  className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2.5 py-1 font-medium text-ink-secondary hover:border-brand/50 hover:text-brand"
                >
                  Size Position
                </Link>
                <Link
                  href={`/desk?symbol=${encodeURIComponent(selectedSymbol)}&exchange=${selectedExchange}&side=BUY`}
                  className="rounded bg-brand px-3 py-1 font-bold text-white hover:bg-[#175BB5]"
                >
                  BUY on Desk
                </Link>
              </div>
            </div>

            <StockAIReport symbol={selectedSymbol} exchange={selectedExchange} />
          </>
        ) : (
          filteredItems.length > 0 && (
            <div className="panel p-4 text-center text-xs text-ink-muted">
              Click any stock row above to view its <span className="font-semibold text-ink-primary">complete live info</span> (Fundamentals, Technicals, News &amp; Internet Mood, Stock Mood, Entry/Stop/Targets, Reasons &amp; Risks).
            </div>
          )
        )}
      </div>
    </div>
  );
}
