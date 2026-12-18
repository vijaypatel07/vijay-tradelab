"use client";

import React from "react";
import { cn } from "@/lib/cn";
import type { FreshnessTier, OrderSide, OrderStatus, Segment } from "@/types/api";

export function FreshnessBadge({
  tier,
  source,
  compact = false,
}: {
  tier: FreshnessTier;
  source?: string;
  compact?: boolean;
}) {
  const styles: Record<FreshnessTier, { dot: string; box: string; label: string }> = {
    LIVE: {
      dot: "bg-emerald-500 animate-pulse",
      box: "border-emerald-200/80 bg-emerald-50 text-emerald-700 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300",
      label: "LIVE",
    },
    DELAYED: {
      dot: "bg-amber-500",
      box: "border-amber-200/80 bg-amber-50 text-amber-700 dark:border-amber-800/70 dark:bg-amber-950/60 dark:text-amber-300",
      label: "DELAYED",
    },
    EOD_HISTORICAL: {
      dot: "bg-blue-500",
      box: "border-blue-200/80 bg-blue-50 text-blue-700 dark:border-blue-800/70 dark:bg-blue-950/60 dark:text-blue-300",
      label: "EOD",
    },
  };

  const cfg = styles[tier] ?? styles.DELAYED;

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[10px] font-semibold tracking-wider uppercase",
        cfg.box
      )}
      title={source ? `Feed: ${source} (${tier})` : tier}
    >
      <span className={cn("h-1.5 w-1.5 rounded-full", cfg.dot)} />
      <span>{cfg.label}</span>
      {!compact && source && (
        <span className="border-l border-current/25 pl-1.5 font-mono text-[9px] opacity-85">
          {source}
        </span>
      )}
    </span>
  );
}

export function OrderStatusBadge({ status }: { status: OrderStatus }) {
  const map: Record<OrderStatus, string> = {
    FILLED:
      "border-emerald-200/80 bg-emerald-50 text-emerald-700 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300",
    PARTIAL:
      "border-amber-200/80 bg-amber-50 text-amber-700 dark:border-amber-800/70 dark:bg-amber-950/60 dark:text-amber-300",
    OPEN:
      "border-blue-200/80 bg-blue-50 text-blue-700 dark:border-blue-800/70 dark:bg-blue-950/60 dark:text-blue-300",
    CANCELLED:
      "border-slate-200 bg-slate-100 text-slate-600 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300",
    REJECTED:
      "border-rose-200/80 bg-rose-50 text-rose-700 dark:border-rose-800/70 dark:bg-rose-950/60 dark:text-rose-300",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase",
        map[status]
      )}
    >
      {status}
    </span>
  );
}

export function SideBadge({ side }: { side: OrderSide }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2 py-0.5 font-mono text-[10px] font-bold uppercase",
        side === "BUY"
          ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300"
          : "bg-rose-50 text-rose-700 dark:bg-rose-950/60 dark:text-rose-300"
      )}
    >
      {side}
    </span>
  );
}

export function SegmentBadge({ segment }: { segment: Segment }) {
  const map: Record<Segment, string> = {
    CNC: "bg-blue-50 text-blue-700 border-blue-200/80 dark:bg-blue-950/60 dark:text-blue-300 dark:border-blue-800/70",
    MIS: "bg-amber-50 text-amber-700 border-amber-200/80 dark:bg-amber-950/60 dark:text-amber-300 dark:border-amber-800/70",
    RAW: "bg-violet-50 text-violet-700 border-violet-200/80 dark:bg-violet-950/60 dark:text-violet-300 dark:border-violet-800/70",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2 py-0.5 font-mono text-[10px] font-medium",
        map[segment]
      )}
    >
      {segment}
    </span>
  );
}
