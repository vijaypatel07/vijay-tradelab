"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Building2, Loader2, RefreshCw } from "lucide-react";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import type { FiiDiiResponse, FiiDiiRow } from "@/types/api";

function fmtCrParts(val: number | null | undefined): {
  amount: string;
  suffix: string | null;
} {
  if (val === null || val === undefined || !Number.isFinite(val)) {
    return { amount: "—", suffix: null };
  }
  const sign = val > 0 ? "+" : val < 0 ? "−" : "";
  const num = Math.abs(val).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return { amount: `${sign}₹${num}`, suffix: "Cr" };
}

function fmtCompactCr(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  return `₹${val.toLocaleString("en-IN", { maximumFractionDigits: 0 })} Cr`;
}

function FlowRowCard({ label, row }: { label: string; row: FiiDiiRow | null }) {
  const net = row?.net_value ?? null;
  const pos = (net ?? 0) >= 0;
  const { amount, suffix } = fmtCrParts(net);

  return (
    <div className="flex h-full min-w-0 flex-col rounded-xl border border-subtle bg-elevated/50 p-3">
      {/* Header: aligned heading + single-line NET badge */}
      <div className="flex min-h-[32px] items-start justify-between gap-1.5">
        <span className="min-w-0 text-[12px] font-semibold leading-4 text-ink-primary">
          {label}
        </span>
        {net !== null && (
          <span
            className={cn(
              "shrink-0 whitespace-nowrap rounded-full px-1.5 py-1 text-[10px] font-semibold leading-none tracking-tight",
              pos ? "bg-emerald-500/15 text-bull" : "bg-rose-500/15 text-bear"
            )}
          >
            {pos ? "NET BUY" : "NET SELL"}
          </span>
        )}
      </div>

      {/* Main value: single-line, exact same vertical start, tabular numerals */}
      <div
        className={cn(
          "mt-3 flex min-h-[24px] flex-nowrap items-baseline gap-x-1 whitespace-nowrap text-[16px] font-bold leading-6 tracking-tight tabular-nums",
          net === null ? "text-ink-muted" : pos ? "text-bull" : "text-bear"
        )}
      >
        <span>{amount}</span>
        {suffix && <span className="text-[13px] font-semibold opacity-90">{suffix}</span>}
      </div>

      {/* Divider + equal-width Buy / Sell columns */}
      <div className="mt-auto pt-3">
        <div className="grid grid-cols-2 gap-2 border-t border-subtle/80 pt-2.5">
          <div className="min-w-0 text-left">
            <div className="text-[10px] font-medium leading-tight text-ink-muted">
              Buy
            </div>
            <div className="mt-0.5 truncate whitespace-nowrap text-[11px] font-semibold leading-tight text-ink-primary tabular-nums">
              {fmtCompactCr(row?.buy_value)}
            </div>
          </div>
          <div className="min-w-0 text-right">
            <div className="text-[10px] font-medium leading-tight text-ink-muted">
              Sell
            </div>
            <div className="mt-0.5 truncate whitespace-nowrap text-[11px] font-semibold leading-tight text-ink-primary tabular-nums">
              {fmtCompactCr(row?.sell_value)}
            </div>
          </div>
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
          <h2 className="mt-0.5 text-[14px] font-bold leading-5 tracking-tight text-ink-primary">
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
        <div className="grid grid-cols-1 items-stretch gap-2.5 sm:grid-cols-2">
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
