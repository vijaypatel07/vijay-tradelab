"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Globe2, Loader2, RefreshCw } from "lucide-react";
import { GlidingTabs } from "@/components/GlidingTabs";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import type { GlobalMacroResponse } from "@/types/api";

type GroupTab = "Americas" | "Europe" | "Asia" | "Macro";

export function GlobalMacroPanel() {
  const [data, setData] = useState<GlobalMacroResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState<GroupTab>("Americas");

  const load = useCallback(async (refresh = false) => {
    setLoading(true);
    try {
      const res = await quantApi.getGlobalMacro(refresh);
      setData(res);
    } catch {
      setData(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const rows = data?.groups?.[tab] ?? [];

  return (
    <section className="ph-card space-y-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="ph-kicker flex items-center gap-1.5">
            <Globe2 className="h-3 w-3 text-brand" />
            DELAYED · Yahoo Finance
          </div>
          <h2 className="mt-0.5 text-base font-extrabold tracking-tight text-ink-primary">
            Global Indices &amp; Macro
          </h2>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <GlidingTabs
            ariaLabel="Global market group"
            value={tab}
            onChange={setTab}
            options={[
              { value: "Americas", label: "Americas" },
              { value: "Europe", label: "Europe" },
              { value: "Asia", label: "Asia" },
              { value: "Macro", label: "Macro & Gold" },
            ]}
          />
          <button
            type="button"
            onClick={() => void load(true)}
            disabled={loading}
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-subtle bg-elevated text-ink-secondary hover:border-brand/50 hover:text-brand disabled:opacity-50"
            aria-label="Refresh global and macro quotes"
          >
            <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
          </button>
        </div>
      </div>

      {loading && (
        <div className="flex items-center justify-center gap-2 py-8 text-xs text-ink-muted">
          <Loader2 className="h-4 w-4 animate-spin text-brand" />
          Loading delayed global &amp; macro data…
        </div>
      )}

      {!loading && rows.length === 0 && (
        <p className="py-6 text-center text-xs text-ink-muted">
          Global &amp; macro quotes are temporarily unavailable (backend offline or upstream throttled).
        </p>
      )}

      {!loading && rows.length > 0 && (
        <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
          {rows.map((item) => {
            const pct = item.change_pct ?? 0;
            const up = pct >= 0;
            const avail = item.price !== null && item.price !== undefined;
            return (
              <div
                key={item.symbol}
                className="rounded-xl border border-subtle bg-elevated/50 p-3"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="truncate text-xs font-extrabold text-ink-primary">
                      {item.name}
                    </div>
                    <div className="font-mono text-[10px] text-ink-muted">
                      {item.symbol} · {item.freshness}
                    </div>
                  </div>
                  {avail ? (
                    <span
                      className={cn(
                        "rounded-full px-2 py-0.5 font-mono text-[10px] font-bold",
                        up ? "bg-emerald-500/15 text-bull" : "bg-rose-500/15 text-bear"
                      )}
                    >
                      {up ? "+" : "−"}
                      {Math.abs(pct).toFixed(2)}%
                    </span>
                  ) : (
                    <span className="rounded-full bg-subtle/60 px-2 py-0.5 text-[10px] font-bold text-ink-muted">
                      N/A
                    </span>
                  )}
                </div>
                <div className="mt-2 font-mono text-lg font-extrabold text-ink-primary">
                  {avail
                    ? item.symbol === "GOLD_INR_10G"
                      ? `₹${item.price!.toLocaleString("en-IN", { maximumFractionDigits: 0 })}`
                      : item.price!.toLocaleString("en-US", { maximumFractionDigits: item.symbol === "USDINR=X" ? 4 : 2 })
                    : "—"}
                </div>
                <div className="mt-0.5 text-[10px] text-ink-muted">{item.source}</div>
              </div>
            );
          })}
        </div>
      )}

      {data?.disclaimer && (
        <p className="text-[10px] text-ink-muted">{data.disclaimer}</p>
      )}
    </section>
  );
}
