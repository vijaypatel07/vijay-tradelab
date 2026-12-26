"use client";

import React from "react";
import { cn } from "@/lib/cn";
import { formatINR, toNum } from "@/lib/format";
import type { MarketStatusInfo, PortfolioSummary } from "@/types/api";

export type TradeLabTabId =
  | "dashboard"
  | "watchlist"
  | "positions"
  | "holdings"
  | "orders"
  | "closed"
  | "funds"
  | "reports";

export const TRADE_LAB_TABS: Array<{ id: TradeLabTabId; label: string }> = [
  { id: "dashboard", label: "Dashboard" },
  { id: "watchlist", label: "Watchlist" },
  { id: "positions", label: "Positions" },
  { id: "holdings", label: "Holdings" },
  { id: "orders", label: "Orders" },
  { id: "closed", label: "Closed trades" },
  { id: "funds", label: "Funds" },
  { id: "reports", label: "Reports" },
];

interface TradeLabHeaderProps {
  portfolio: PortfolioSummary | null;
  marketStatus: MarketStatusInfo | null;
  activeTab: TradeLabTabId;
  onTabChange: (tab: TradeLabTabId) => void;
}

function formatSinceDate(raw?: string | null): string {
  if (!raw) return "—";
  const date = new Date(raw);
  if (Number.isNaN(date.getTime())) return raw.slice(0, 10);
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    year: "2-digit",
  }).formatToParts(date);
  const day = parts.find((p) => p.type === "day")?.value ?? "";
  const month = parts.find((p) => p.type === "month")?.value ?? "";
  const year = parts.find((p) => p.type === "year")?.value ?? "";
  return `${day} ${month} ${year}`.trim();
}

export function TradeLabHeader({
  portfolio,
  marketStatus,
  activeTab,
  onTabChange,
}: TradeLabHeaderProps) {
  const initialCapital = toNum(portfolio?.initial_capital);
  const netEquity = toNum(portfolio?.net_equity, initialCapital);
  const accountChange = netEquity - initialCapital;
  const accountReturnPct =
    portfolio?.net_return_pct !== undefined
      ? toNum(portfolio.net_return_pct)
      : initialCapital > 0
        ? (accountChange / initialCapital) * 100
        : 0;

  const todayPnl =
    toNum(portfolio?.today_realized_pnl) + toNum(portfolio?.unrealized_pnl);
  const availableCash = Math.max(
    0,
    toNum(
      portfolio?.available_cash,
      toNum(portfolio?.cash_balance) - toNum(portfolio?.reserved_cash)
    )
  );
  const marginUsed = Math.max(0, toNum(portfolio?.reserved_cash));
  const marketValue = toNum(portfolio?.market_value);
  const investedCost = toNum(portfolio?.invested_cost);
  const unrealizedPnl = toNum(portfolio?.unrealized_pnl);

  const todayPnlDisplay =
    todayPnl >= 0
      ? `+${formatINR(todayPnl, { decimals: 0 })}`
      : formatINR(todayPnl, { decimals: 0 });

  const statusText = marketStatus?.is_open
    ? "Market open · orders fill live"
    : "Market closed · orders wait for 9:15 AM";

  return (
    <div className="space-y-3">
      {/* 4 KPI Summary Cards */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {/* 1. Account Value (navy gradient highlight) */}
        <div className="rounded-xl border border-[#1d3e7a]/65 bg-gradient-to-br from-[#0e2d63] via-[#0b2149] to-[#08152e] p-4 shadow-sm">
          <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#8fa8d4]">
            Account Value
          </div>
          <div className="num-mono mt-1.5 text-2xl font-bold tracking-tight text-white">
            {formatINR(netEquity, { decimals: 0 })}
          </div>
          <div className="num-mono mt-1 text-[11px] text-[#8fa8d4]">
            <span
              className={cn(
                accountChange > 0 && "text-emerald-300",
                accountChange < 0 && "text-rose-300"
              )}
            >
              {formatINR(accountChange, { decimals: 0 })}{" "}
              {Math.abs(accountReturnPct).toFixed(2)}%
            </span>{" "}
            since {formatSinceDate(portfolio?.created_at)}
          </div>
        </div>

        {/* 2. Today's P&L */}
        <div className="rounded-xl border border-subtle bg-surface p-4">
          <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-ink-muted">
            Today&apos;s P&amp;L
          </div>
          <div
            className={cn(
              "num-mono mt-1.5 text-2xl font-bold tracking-tight",
              todayPnl > 0
                ? "text-bull"
                : todayPnl < 0
                  ? "text-bear"
                  : "text-ink-primary"
            )}
          >
            {todayPnlDisplay}
          </div>
          <div className="mt-1 text-[11px] text-ink-muted">
            Open and closed trades today
          </div>
        </div>

        {/* 3. Available to Trade */}
        <div className="rounded-xl border border-subtle bg-surface p-4">
          <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-ink-muted">
            Available to Trade
          </div>
          <div className="num-mono mt-1.5 text-2xl font-bold tracking-tight text-ink-primary">
            {formatINR(availableCash, { decimals: 0 })}
          </div>
          <div className="num-mono mt-1 text-[11px] text-ink-muted">
            Margin used {formatINR(marginUsed, { decimals: 0 })}
          </div>
        </div>

        {/* 4. Holdings Value */}
        <div className="rounded-xl border border-subtle bg-surface p-4">
          <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-ink-muted">
            Holdings Value
          </div>
          <div className="num-mono mt-1.5 text-2xl font-bold tracking-tight text-ink-primary">
            {formatINR(marketValue, { decimals: 0 })}
          </div>
          <div className="num-mono mt-1 text-[11px] text-ink-muted">
            Invested {formatINR(investedCost, { decimals: 0 })} ·{" "}
            <span
              className={cn(
                unrealizedPnl > 0 && "text-bull",
                unrealizedPnl < 0 && "text-bear"
              )}
            >
              {formatINR(unrealizedPnl, { decimals: 0 })}
            </span>
          </div>
        </div>
      </div>

      {/* Horizontal Sub-Nav Pill Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-subtle bg-surface px-2.5 py-2">
        <div
          role="tablist"
          aria-label="Trade Lab sections"
          className="flex flex-wrap items-center gap-1"
        >
          {TRADE_LAB_TABS.map((tab) => {
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => onTabChange(tab.id)}
                className={cn(
                  "whitespace-nowrap rounded-lg px-3 py-1.5 text-xs transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand",
                  active
                    ? "bg-brand/15 font-semibold text-brand dark:bg-[#152847] dark:text-[#60a5fa]"
                    : "font-medium text-ink-secondary hover:bg-elevated hover:text-ink-primary"
                )}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        <span
          className={cn(
            "px-2 text-[11px] font-medium whitespace-nowrap",
            marketStatus?.is_open ? "text-bull" : "text-ink-muted"
          )}
        >
          {statusText}
        </span>
      </div>
    </div>
  );
}
