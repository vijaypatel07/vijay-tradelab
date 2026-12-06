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
      dot: "bg-emerald-400 animate-pulse",
      box: "border-emerald-500/40 bg-emerald-500/10 text-emerald-400",
      label: "LIVE",
    },
    DELAYED: {
      dot: "bg-amber-400",
      box: "border-amber-500/40 bg-amber-500/10 text-amber-400",
      label: "DELAYED",
    },
    EOD_HISTORICAL: {
      dot: "bg-sky-400",
      box: "border-sky-500/40 bg-sky-500/10 text-sky-400",
      label: "EOD",
    },
  };

  const cfg = styles[tier] ?? styles.DELAYED;

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded border px-1.5 py-0.5 text-[10px] font-semibold tracking-wider uppercase",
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
    FILLED: "border-emerald-500/40 bg-emerald-500/10 text-emerald-400",
    PARTIAL: "border-amber-500/40 bg-amber-500/10 text-amber-400",
    OPEN: "border-sky-500/40 bg-sky-500/10 text-sky-400",
    CANCELLED: "border-slate-500/40 bg-slate-500/10 text-ink-muted",
    REJECTED: "border-rose-500/40 bg-rose-500/10 text-rose-400",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase",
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
        "inline-flex items-center rounded px-1.5 py-0.5 font-mono text-[10px] font-bold uppercase",
        side === "BUY"
          ? "bg-emerald-500/15 text-emerald-400"
          : "bg-rose-500/15 text-rose-400"
      )}
    >
      {side}
    </span>
  );
}

export function SegmentBadge({ segment }: { segment: Segment }) {
  const map: Record<Segment, string> = {
    CNC: "bg-sky-500/10 text-sky-400 border-sky-500/30",
    MIS: "bg-amber-500/10 text-amber-400 border-amber-500/30",
    RAW: "bg-purple-500/10 text-purple-400 border-purple-500/30",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center rounded border px-1.5 py-0.5 font-mono text-[10px] font-medium",
        map[segment]
      )}
    >
      {segment}
    </span>
  );
}
