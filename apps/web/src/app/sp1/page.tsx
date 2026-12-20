"use client";

import React, { Suspense } from "react";
import { StrategyWorkspacePage } from "@/components/StrategyWorkspacePage";

export default function Sp1Page() {
  return (
    <Suspense
      fallback={
        <div className="panel p-8 text-center text-xs text-ink-muted">
          Loading S&amp;P1 — AI Stock Analyst...
        </div>
      }
    >
      <StrategyWorkspacePage variant="sp1" />
    </Suspense>
  );
}
