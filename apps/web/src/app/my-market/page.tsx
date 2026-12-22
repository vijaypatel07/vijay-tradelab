"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  ArrowRight,
  BarChart3,
  Compass,
  Globe2,
  LayoutGrid,
  LineChart,
  Radar,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { FiiDiiPanel } from "@/components/FiiDiiPanel";
import { FollowTheMoney } from "@/components/FollowTheMoney";
import { GlidingTabs } from "@/components/GlidingTabs";
import { GlobalMacroPanel } from "@/components/GlobalMacroPanel";
import { LiveMarketNews } from "@/components/LiveMarketNews";
import { MoneyFlowAndMovers } from "@/components/MoneyFlowAndMovers";
import { StockQuickDrawer, type QuickDrawerStock } from "@/components/StockQuickDrawer";
import { quantApi } from "@/lib/api";
import { toNum } from "@/lib/format";
import type { MarketOverviewResponse, Sp1ScreenerResponse } from "@/types/api";

type MarketTab = "hub" | "fii_dii" | "global" | "news" | "rotation";

const MARKET_MODULES = [
  { href: "/", title: "Market Pulse", desc: "NIFTY 50, BANKNIFTY, SENSEX, INDIA VIX, Mood Gauge & Stories.", icon: Activity, status: "Delayed/EOD" },
  { href: "/markets", title: "Market Overview & Movers", desc: "Benchmark indices, liquid NSE gainers & losers, sector explorer.", icon: Globe2, status: "Active" },
  { href: "/treemap", title: "Treemap & Heatmap", desc: "Sector-grouped stock heatmap across 6 NSE equity universes.", icon: LayoutGrid, status: "Active" },
  { href: "/sp1", title: "Swing Screener (S&P1)", desc: "Multi-universe technical + mood BUY signal screener.", icon: Sparkles, status: "Active" },
  { href: "/sp2", title: "Positional Signals (S&P2)", desc: "Deterministic weekly + daily trend checklist with regime gate.", icon: ShieldCheck, status: "Active" },
  { href: "/scanner", title: "Scanner & Alerts", desc: "Custom AND/OR RSI, EMA, volume & MACD filters with saved screens.", icon: Radar, status: "Active" },
  { href: "/chart", title: "Interactive Charts", desc: "Lightweight Charts with EMA, SMA, BB, RSI, MACD & markers.", icon: LineChart, status: "Active" },
  { href: "/analytics", title: "Portfolio Analytics", desc: "Win rate, drawdown, equity curve & profit factor.", icon: BarChart3, status: "Active" },
];

export default function MyMarketPage() {
  const [tab, setTab] = useState<MarketTab>("hub");
  const [overview, setOverview] = useState<MarketOverviewResponse | null>(null);
  const [scan, setScan] = useState<Sp1ScreenerResponse | null>(null);
  const [drawerStock, setDrawerStock] = useState<QuickDrawerStock | null>(null);

  const loadRotation = useCallback(async () => {
    const [ov, sc] = await Promise.allSettled([
      quantApi.getMarketOverview(),
      quantApi.runSp1Screener({ mode: "both", min_score: 65, limit: 150 }),
    ]);
    if (ov.status === "fulfilled") setOverview(ov.value);
    if (sc.status === "fulfilled") setScan(sc.value);
  }, []);

  useEffect(() => {
    if (tab === "rotation" && !overview) {
      void loadRotation();
    }
  }, [tab, overview, loadRotation]);

  const openDrawer = (symbol: string, exchange: "NSE" | "BSE") => {
    const m = overview?.movers?.find((x) => x.symbol === symbol);
    const h = scan?.items?.find((x) => x.symbol === symbol);
    setDrawerStock({
      symbol,
      exchange,
      companyName: m?.company_name ?? h?.company_name,
      sector: m?.sector ?? h?.industry ?? undefined,
      lastPrice: m ? toNum(m.last_price) : h?.last_price,
      changePct: m ? toNum(m.change_pct) : undefined,
      hit: h,
    });
  };

  return (
    <div className="mx-auto max-w-[1280px] space-y-5">
      <div>
        <div className="ph-kicker flex items-center gap-1.5">
          <Compass className="h-3 w-3 text-brand" />
          Swing &amp; Positional Hub · Zero Intraday / Zero F&amp;O
        </div>
        <h1 className="mt-1 text-2xl font-extrabold tracking-tight text-ink-primary">
          My Market
        </h1>
        <p className="mt-1 max-w-2xl text-xs text-ink-muted">
          Interconnected market research modules: overview, FII/DII provisional flows, global indices &amp; macro, news headlines, and sector rotation.
        </p>
      </div>

      <div className="overflow-x-auto pb-1">
        <GlidingTabs
          ariaLabel="My Market sections"
          value={tab}
          onChange={setTab}
          options={[
            { value: "hub", label: "All Modules" },
            { value: "fii_dii", label: "FII / DII Flows" },
            { value: "global", label: "Global & Macro" },
            { value: "news", label: "Market News" },
            { value: "rotation", label: "Sector Rotation" },
          ]}
        />
      </div>

      {tab === "hub" && (
        <div className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
          {MARKET_MODULES.map((m) => {
            const Icon = m.icon;
            return (
              <Link
                key={m.href}
                href={m.href}
                className="ph-card ph-card-hover flex flex-col justify-between gap-3"
              >
                <div>
                  <div className="flex items-center justify-between">
                    <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand/10 text-brand">
                      <Icon className="h-4 w-4" />
                    </span>
                    <span className="rounded-full bg-elevated px-2 py-0.5 text-[10px] font-bold text-ink-muted">
                      {m.status}
                    </span>
                  </div>
                  <h2 className="mt-3 text-sm font-extrabold text-ink-primary">
                    {m.title}
                  </h2>
                  <p className="mt-1 text-xs leading-relaxed text-ink-secondary">
                    {m.desc}
                  </p>
                </div>
                <span className="inline-flex items-center gap-1 text-xs font-bold text-brand">
                  Open <ArrowRight className="h-3.5 w-3.5" />
                </span>
              </Link>
            );
          })}
        </div>
      )}

      {tab === "fii_dii" && <FiiDiiPanel />}
      {tab === "global" && <GlobalMacroPanel />}
      {tab === "news" && <LiveMarketNews limit={18} />}
      {tab === "rotation" && (
        <div className="space-y-4">
          <MoneyFlowAndMovers
            movers={overview?.movers ?? []}
            hits={scan?.items ?? []}
            onSelectSymbol={openDrawer}
          />
          <FollowTheMoney
            indices={overview?.indices ?? []}
            movers={overview?.movers ?? []}
            hits={scan?.items ?? []}
            onSelectSymbol={openDrawer}
          />
        </div>
      )}

      <StockQuickDrawer stock={drawerStock} onClose={() => setDrawerStock(null)} />
    </div>
  );
}
