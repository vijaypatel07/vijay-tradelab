"use client";

import React, { Suspense } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowLeft, ArrowUpRight } from "lucide-react";
import {
  PositionSizeCalculator,
  type PositionCalcPrefill,
} from "@/components/PositionSizeCalculator";
import { toNum } from "@/lib/format";

function PositionSizePageInner() {
  const searchParams = useSearchParams();
  const symbol = (searchParams.get("symbol") || "").trim().toUpperCase();
  const entry = toNum(searchParams.get("entry") || "");
  const stop = toNum(searchParams.get("stop") || "");
  const target = toNum(searchParams.get("target") || "");
  const prefill: PositionCalcPrefill | null =
    symbol || entry > 0 || stop > 0 || target > 0
      ? {
          symbol: symbol || undefined,
          entry: entry > 0 ? entry : undefined,
          stopLoss: stop > 0 ? stop : undefined,
          target: target > 0 ? target : undefined,
        }
      : null;

  return (
    <div className="mx-auto max-w-[1100px] space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link
          href="/screens"
          className="inline-flex items-center gap-1.5 text-xs font-bold text-brand hover:underline"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to screens
        </Link>
        <div className="flex items-center gap-3">
          <Link href="/compare" className="inline-flex items-center gap-1 text-xs font-bold text-brand hover:underline">
            Compare stocks <ArrowUpRight className="h-3.5 w-3.5" />
          </Link>
          <Link href="/sp1" className="inline-flex items-center gap-1 text-xs font-bold text-brand hover:underline">
            S&amp;P1 screener <ArrowUpRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </div>

      <PositionSizeCalculator prefill={prefill} defaultCapital={500000} />

      <section className="grid gap-4 md:grid-cols-3">
        {[
          {
            title: "How much should you risk?",
            body: "0.5% suits beginners and difficult markets. 1% is a common choice for swing/positional trades. 2% is for tested methods. 5% or more can cause damage that is hard to repair.",
          },
          {
            title: "Place the stop first",
            body: "Put the stop where the setup is proven wrong — such as below the last swing low or the S&P1/S&P2 stop-loss level — then let the calculator decide the quantity.",
          },
          {
            title: "Three limits worth adding",
            body: "Keep any one stock below ~20–25% of capital even when the stop is tight. Cap total open risk across five trades. Remember a stop is not a guarantee — gaps can open below it, especially around results.",
          },
        ].map((g) => (
          <div key={g.title} className="ph-card">
            <h3 className="text-sm font-extrabold tracking-tight">{g.title}</h3>
            <p className="mt-2 text-xs leading-relaxed text-ink-secondary">{g.body}</p>
          </div>
        ))}
      </section>

      <p className="text-center text-[11px] text-ink-muted">
        Educational tool only — not personalised position-sizing or investment advice.
      </p>
    </div>
  );
}

export default function PositionSizePage() {
  return (
    <Suspense
      fallback={
        <div className="ph-card p-8 text-center text-xs text-ink-muted">
          Loading position size calculator...
        </div>
      }
    >
      <PositionSizePageInner />
    </Suspense>
  );
}
