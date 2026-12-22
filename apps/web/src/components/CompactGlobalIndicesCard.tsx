"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { MiniSparkline } from "@/components/MiniSparkline";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import type { GlobalMacroResponse } from "@/types/api";

type Tab = "Americas" | "Europe" | "Asia" | "Macro";

export function CompactGlobalIndicesCard() {
  const [tab, setTab] = useState<Tab>("Americas");
  const [data, setData] = useState<GlobalMacroResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await quantApi.getGlobalMacro();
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

  const rows = (data?.groups?.[tab] ?? []).slice(0, 6);

  return (
    <div className="ph-card flex h-full flex-col justify-between p-4">
      <div>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-extrabold tracking-tight text-ink-primary">
            Global Indices
          </h2>
          <div className="flex items-center gap-0.5 rounded-lg border border-subtle bg-elevated p-0.5 text-[10px]">
            {(["Americas", "Europe", "Asia", "Macro"] as Tab[]).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setTab(t)}
                className={cn(
                  "rounded-md px-2 py-0.5 font-semibold transition",
                  tab === t
                    ? "bg-surface text-ink-primary shadow-sm"
                    : "text-ink-muted hover:text-ink-primary"
                )}
              >
                {t}
              </button>
            ))}
          </div>
        </div>

        {loading && (
          <div className="flex items-center justify-center gap-2 py-10 text-xs text-ink-muted">
            <Loader2 className="h-4 w-4 animate-spin text-brand" />
            Loading delayed quotes…
          </div>
        )}

        {!loading && rows.length === 0 && (
          <div className="py-10 text-center text-xs text-ink-muted">
            Global quotes unavailable right now.
          </div>
        )}

        {!loading && rows.length > 0 && (
          <div className="divide-y divide-subtle/60">
            {rows.map((item) => {
              const avail = item.price !== null && item.price !== undefined;
              const pct = item.change_pct ?? 0;
              const up = pct >= 0;
              return (
                <div
                  key={item.symbol}
                  className="grid grid-cols-[minmax(0,1fr)_52px_auto_52px] items-center gap-2 py-2 text-xs"
                >
                  <span className="truncate font-semibold text-ink-primary">
                    {item.name}
                  </span>
                  <MiniSparkline
                    changePct={avail ? pct : 0}
                    seed={item.symbol}
                    width={48}
                    height={18}
                    className={cn(!avail && "opacity-25")}
                  />
                  <span className="text-right font-mono text-[11px] font-bold text-ink-primary">
                    {avail
                      ? item.symbol === "GOLD_INR_10G"
                        ? `₹${Math.round(item.price!).toLocaleString("en-IN")}`
                        : item.price!.toLocaleString("en-US", {
                            maximumFractionDigits: item.symbol === "USDINR=X" ? 2 : 2,
                          })
                      : "—"}
                  </span>
                  <span
                    className={cn(
                      "text-right font-mono text-[10.5px] font-bold",
                      !avail ? "text-ink-muted" : up ? "text-bull" : "text-bear"
                    )}
                  >
                    {avail ? `${up ? "+" : "−"}${Math.abs(pct).toFixed(2)}%` : "N/A"}
                  </span>
                </div>
              );
            })}
          </div>
        )}
      </div>

      <p className="mt-3 border-t border-subtle/60 pt-2 text-center text-[10px] text-ink-muted">
        Delayed Yahoo Finance · Gold INR estimated
      </p>
    </div>
  );
}
