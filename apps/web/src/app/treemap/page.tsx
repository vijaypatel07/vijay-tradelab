"use client";

import React, { useCallback, useEffect, useState } from "react";
import { LayoutGrid, Loader2, RefreshCw } from "lucide-react";
import { GlidingTabs } from "@/components/GlidingTabs";
import { SectorHeatmap } from "@/components/SectorHeatmap";
import { StockQuickDrawer, type QuickDrawerStock } from "@/components/StockQuickDrawer";
import { quantApi } from "@/lib/api";
import { toNum } from "@/lib/format";
import { cn } from "@/lib/cn";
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

export default function TreemapPage() {
  const [universe, setUniverse] = useState<Sp1UniverseId>("nifty500");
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
          limit: 200,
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

  const openDrawer = (symbol: string, exchange: "NSE" | "BSE") => {
    const mover = overview?.movers?.find((m) => m.symbol === symbol);
    const hit = scan?.items?.find((i) => i.symbol === symbol);
    setDrawerStock({
      symbol,
      exchange,
      companyName: mover?.company_name ?? hit?.company_name,
      sector: mover?.sector ?? hit?.industry ?? undefined,
      lastPrice: mover ? toNum(mover.last_price) : hit?.last_price,
      changePct: mover ? toNum(mover.change_pct) : undefined,
      hit,
    });
  };

  return (
    <div className="mx-auto max-w-[1280px] space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="ph-kicker flex items-center gap-1.5">
            <LayoutGrid className="h-3 w-3 text-brand" />
            Stock-only market heatmap · EOD / Delayed
          </div>
          <h1 className="mt-1 text-2xl font-extrabold tracking-tight text-ink-primary">
            Treemap &amp; Sector Strength
          </h1>
          <p className="mt-0.5 text-xs text-ink-muted">
            Select an NSE equity universe to explore sector-grouped BUY setups and liquid movers. Click any tile to inspect its trade plan.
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
          onChange={setUniverse}
          options={UNIVERSES.map((u) => ({ value: u.value, label: u.label }))}
        />
      </div>

      {loading && (
        <div className="ph-card flex items-center justify-center gap-2 py-12 text-xs text-ink-muted">
          <Loader2 className="h-4 w-4 animate-spin text-brand" />
          Loading {UNIVERSES.find((u) => u.value === universe)?.label} heatmap…
        </div>
      )}

      {!loading && (
        <SectorHeatmap
          hits={scan?.items ?? []}
          movers={overview?.movers ?? []}
          onSelectSymbol={openDrawer}
        />
      )}

      <p className="text-[11px] text-ink-muted">
        Note: Free constituent CSV lists reflect current index membership (not point-in-time). Full market-cap proportional treemap sizing and timeframe switching are scheduled in Milestone 5.
      </p>

      <StockQuickDrawer stock={drawerStock} onClose={() => setDrawerStock(null)} />
    </div>
  );
}
