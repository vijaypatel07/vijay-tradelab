"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Building2, Loader2, RefreshCw } from "lucide-react";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import type { FiiDiiResponse, FiiDiiRow } from "@/types/api";

function fmtCr(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  const sign = val > 0 ? "+" : val < 0 ? "−" : "";
  return `${sign}₹${Math.abs(val).toLocaleString("en-IN", { maximumFractionDigits: 2 })} Cr`;
}

function FlowRowCard({ label, row }: { label: string; row: FiiDiiRow | null }) {
  const net = row?.net_value ?? null;
  const pos = (net ?? 0) >= 0;
  return (
    <div className="rounded-xl border border-subtle bg-elevated/50 p-3.5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-extrabold text-ink-primary">{label}</span>
        {net !== null && (
          <span
            className={cn(
              "rounded-full px-2 py-0.5 font-mono text-[10px] font-bold",
              pos ? "bg-emerald-500/15 text-bull" : "bg-rose-500/15 text-bear"
            )}
          >
            {pos ? "NET BUY" : "NET SELL"}
          </span>
        )}
      </div>
      <div
        className={cn(
          "mt-2 font-mono text-2xl font-extrabold",
          net === null ? "text-ink-muted" : pos ? "text-bull" : "text-bear"
        )}
      >
        {fmtCr(net)}
      </div>
      <div className="mt-2 grid grid-cols-2 gap-2 border-t border-subtle/80 pt-2 text-[11px]">
        <div>
          <span className="text-ink-muted">Buy: </span>
          <span className="font-mono font-semibold text-ink-primary">
            {row?.buy_value !== null && row?.buy_value !== undefined
              ? `₹${row.buy_value.toLocaleString("en-IN", { maximumFractionDigits: 0 })} Cr`
              : "—"}
          </span>
        </div>
        <div className="text-right">
          <span className="text-ink-muted">Sell: </span>
          <span className="font-mono font-semibold text-ink-primary">
            {row?.sell_value !== null && row?.sell_value !== undefined
              ? `₹${row.sell_value.toLocaleString("en-IN", { maximumFractionDigits: 0 })} Cr`
              : "—"}
          </span>
        </div>
      </div>
    </div>
  );
}

export function FiiDiiPanel() {
  const [data, setData] = useState<FiiDiiResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async (refresh = false) => {
    setLoading(true);
    try {
      const res = await quantApi.getFiiDii(refresh);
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

  return (
    <section className="ph-card space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="ph-kicker flex items-center gap-1.5">
            <Building2 className="h-3 w-3 text-brand" />
            {data?.freshness === "PROVISIONAL_EOD"
              ? `PROVISIONAL EOD${data.reporting_date ? ` · ${data.reporting_date}` : ""}`
              : "NSE Cash Market · Provisional EOD"}
          </div>
          <h2 className="mt-0.5 text-base font-extrabold tracking-tight text-ink-primary">
            FII / DII Flows
          </h2>
        </div>
        <button
          type="button"
          onClick={() => void load(true)}
          disabled={loading}
          className="inline-flex items-center gap-1 rounded-lg border border-subtle bg-elevated px-2.5 py-1 text-[11px] font-semibold text-ink-secondary hover:border-brand/50 hover:text-brand disabled:opacity-50"
        >
          <RefreshCw className={cn("h-3 w-3", loading && "animate-spin")} />
          Refresh
        </button>
      </div>

      {loading && (
        <div className="flex items-center justify-center gap-2 py-8 text-xs text-ink-muted">
          <Loader2 className="h-4 w-4 animate-spin text-brand" />
          Checking NSE provisional FII/DII report…
        </div>
      )}

      {!loading && data?.status === "OK" && (
        <div className="grid gap-3 sm:grid-cols-2">
          <FlowRowCard label="FII / FPI Cash Market" row={data.fii} />
          <FlowRowCard label="DII Cash Market" row={data.dii} />
        </div>
      )}

      {!loading && (!data || data.status !== "OK") && (
        <div className="rounded-xl border border-subtle bg-elevated/40 p-4 text-xs text-ink-muted">
          {data?.note ||
            "NSE provisional FII/DII feed is unavailable from this host. No fabricated values are displayed."}
        </div>
      )}
    </section>
  );
}
