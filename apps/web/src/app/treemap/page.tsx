"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { LayoutGrid, Loader2, RefreshCw, Search } from "lucide-react";
import { GlidingTabs } from "@/components/GlidingTabs";
import { StockQuickDrawer, type QuickDrawerStock } from "@/components/StockQuickDrawer";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatINR, toNum } from "@/lib/format";
import type {
  MarketOverviewResponse,
  Sp1ScreenerResponse,
  Sp1UniverseId,
} from "@/types/api";

const UNIVERSES: Array<{ value: Sp1UniverseId; label: string }> = [
  { value: "nifty500", label: "Nifty 500" },
  { value: "total_market_750", label: "Total Market 750" },
  { value: "smallcap_250", label: "Smallcap 250" },
  { value: "smallcap_500", label: "Smallcap 500" },
  { value: "microcap_250", label: "Microcap 250" },
  { value: "all_nse_eq", label: "All NSE EQ" },
];

type SizeMode = "score" | "turnover" | "equal";

function tileBg(score: number, retPct: number): string {
  if (retPct < -2) return "bg-rose-600/85 text-white border-rose-400/50";
  if (retPct < 0) return "bg-rose-500/20 text-bear border-rose-500/35";
  if (score >= 82 || retPct >= 8) return "bg-emerald-600 text-white border-emerald-400/50";
  if (score >= 72 || retPct >= 2) return "bg-emerald-500/25 text-bull border-emerald-500/40";
  return "bg-emerald-500/12 text-bull border-emerald-500/25";
}

export default function TreemapPage() {
  const [universe, setUniverse] = useState<Sp1UniverseId>("nifty500");
  const [sizeMode, setSizeMode] = useState<SizeMode>("score");
  const [search, setSearch] = useState("");
  const [sectorFilter, setSectorFilter] = useState("ALL");
  const [scan, setScan] = useState<Sp1ScreenerResponse | null>(null);
  const [overview, setOverview] = useState<MarketOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [drawerStock, setDrawerStock] = useState<QuickDrawerStock | null>(null);

  const loadData = useCallback(async (uni: Sp1UniverseId) => {
    setLoading(true);
    try {
      const [ov, sc] = await Promise.allSettled([
        quantApi.getMarketOverview(),
        quantApi.runSp1Screener({
          universe: uni,
          mode: "both",
          min_score: 50,
          limit: 250,
        }),
      ]);
      if (ov.status === "fulfilled") setOverview(ov.value);
      if (sc.status === "fulfilled") setScan(sc.value);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData(universe);
  }, [universe, loadData]);

  const sectors = useMemo(() => {
    const set = new Set<string>();
    for (const h of scan?.items ?? []) {
      set.add(h.industry?.trim() || "Other");
    }
    return ["ALL", ...Array.from(set).sort()];
  }, [scan]);

  const grouped = useMemo(() => {
    const q = search.trim().toUpperCase();
    const map = new Map<string, NonNullable<Sp1ScreenerResponse["items"]>>();
    for (const h of scan?.items ?? []) {
      const sec = h.industry?.trim() || "Other";
      if (sectorFilter !== "ALL" && sec !== sectorFilter) continue;
      if (q && !h.symbol.toUpperCase().includes(q) && !h.company_name.toUpperCase().includes(q)) {
        continue;
      }
      const list = map.get(sec) ?? [];
      list.push(h);
      map.set(sec, list);
    }
    return Array.from(map.entries()).sort((a, b) => b[1].length - a[1].length);
  }, [scan, search, sectorFilter]);

  const totalShown = grouped.reduce((acc, [, list]) => acc + list.length, 0);

  return (
    <div className="mx-auto max-w-[1280px] space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="ph-kicker flex items-center gap-1.5">
            <LayoutGrid className="h-3 w-3 text-brand" />
            Stock-only treemap · EOD{scan?.as_of_session ? ` · ${scan.as_of_session}` : ""}
          </div>
          <h1 className="mt-1 text-2xl font-extrabold tracking-tight text-ink-primary">
            Treemap &amp; Sector Heatmap
          </h1>
          <p className="mt-0.5 text-xs text-ink-muted">
            Showing only constituents from{" "}
            <strong>{UNIVERSES.find((u) => u.value === universe)?.label}</strong>. Click any tile to inspect its trade plan.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadData(universe)}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-subtle bg-surface px-3 py-1.5 text-xs font-semibold text-ink-secondary transition hover:border-brand/50 hover:text-brand disabled:opacity-50"
        >
          <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
          Refresh
        </button>
      </div>

      <div className="overflow-x-auto pb-1">
        <GlidingTabs
          ariaLabel="Select market universe"
          value={universe}
          onChange={(u) => {
            setSectorFilter("ALL");
            setUniverse(u);
          }}
          options={UNIVERSES.map((u) => ({ value: u.value, label: u.label }))}
        />
      </div>

      {/* Filters bar */}
      <div className="ph-card flex flex-wrap items-center gap-3 py-3">
        <div className="relative min-w-[200px] flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search stock symbol or company…"
            className="input-terminal w-full py-1.5 pl-8 pr-3 text-xs"
          />
        </div>
        <label className="flex items-center gap-1.5 text-xs text-ink-secondary">
          <span>Sector</span>
          <select
            value={sectorFilter}
            onChange={(e) => setSectorFilter(e.target.value)}
            className="input-terminal py-1.5 pl-2 pr-6 text-xs"
          >
            {sectors.map((s) => (
              <option key={s} value={s}>
                {s === "ALL" ? "All sectors" : s}
              </option>
            ))}
          </select>
        </label>
        <GlidingTabs
          ariaLabel="Tile sizing mode"
          value={sizeMode}
          onChange={setSizeMode}
          options={[
            { value: "score", label: "Size: Score" },
            { value: "turnover", label: "Size: Turnover" },
            { value: "equal", label: "Equal" },
          ]}
        />
        <span className="font-mono text-[11px] font-bold text-ink-muted">
          {totalShown} tiles
        </span>
      </div>

      {loading && (
        <div className="ph-card flex items-center justify-center gap-2 py-12 text-xs text-ink-muted">
          <Loader2 className="h-4 w-4 animate-spin text-brand" />
          Loading {UNIVERSES.find((u) => u.value === universe)?.label} treemap…
        </div>
      )}

      {!loading && grouped.length === 0 && (
        <div className="ph-card py-12 text-center text-xs text-ink-muted">
          No matching stocks in this universe snapshot. Try clearing your search/sector filter or refreshing.
        </div>
      )}

      {!loading && grouped.length > 0 && (
        <div className="grid gap-3 md:grid-cols-2">
          {grouped.map(([sector, items]) => (
            <div key={sector} className="ph-card space-y-2.5 p-3.5">
              <div className="flex items-center justify-between gap-2">
                <h2 className="truncate text-xs font-extrabold text-ink-primary">
                  {sector}
                </h2>
                <span className="rounded-full bg-elevated px-2 py-0.5 font-mono text-[10px] font-bold text-brand">
                  {items.length}
                </span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {items.map((h) => {
                  const ret20 = h.return_20d_pct ?? 0;
                  const weight =
                    sizeMode === "turnover"
                      ? Math.max(1, Math.min(3, Math.round(Math.log10((h.avg_turnover_20d_cr ?? 10) + 1))))
                      : sizeMode === "score"
                        ? h.best_score >= 82
                          ? 2.2
                          : h.best_score >= 72
                            ? 1.5
                            : 1
                        : 1;
                  return (
                    <button
                      key={h.symbol}
                      type="button"
                      title={`${h.company_name} · Price ${formatINR(h.last_price)} · Score ${h.best_score.toFixed(1)} · 20d ${ret20 >= 0 ? "+" : ""}${ret20.toFixed(1)}%`}
                      onClick={() => {
                        const mover = overview?.movers?.find((m) => m.symbol === h.symbol);
                        setDrawerStock({
                          symbol: h.symbol,
                          exchange: h.exchange,
                          companyName: h.company_name,
                          sector,
                          lastPrice: mover ? toNum(mover.last_price) : h.last_price,
                          changePct: mover ? toNum(mover.change_pct) : ret20,
                          hit: h,
                        });
                      }}
                      style={{ flexGrow: weight }}
                      className={cn(
                        "min-w-[88px] rounded-lg border px-2.5 py-2 text-left transition hover:-translate-y-0.5 hover:shadow-md",
                        tileBg(h.best_score, ret20)
                      )}
                    >
                      <div className="font-mono text-[11px] font-extrabold leading-none">
                        {h.symbol}
                      </div>
                      <div className="mt-1 flex items-center justify-between gap-1 font-mono text-[9.5px] opacity-90">
                        <span>S:{h.best_score.toFixed(0)}</span>
                        <span>
                          {ret20 >= 0 ? "+" : "−"}
                          {Math.abs(ret20).toFixed(1)}%
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}

      <p className="text-[11px] text-ink-muted">
        Constituent lists reflect the bundled NSE CSV archives ({scan?.universe_size ?? "—"} symbols). Turnover sizing uses 20-day average traded value when available (free fallback to full licensed market-cap feeds).
      </p>

      <StockQuickDrawer stock={drawerStock} onClose={() => setDrawerStock(null)} />
    </div>
  );
}
