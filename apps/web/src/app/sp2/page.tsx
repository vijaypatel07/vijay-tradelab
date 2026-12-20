"use client";

import React, { Suspense } from "react";
import { StrategyWorkspacePage } from "@/components/StrategyWorkspacePage";

export default function Sp2Page() {
  return (
    <Suspense
      fallback={
        <div className="panel p-8 text-center text-xs text-ink-muted">
          Loading S&amp;P2 — Swing &amp; Positional Signals...
        </div>
      }
    >
      <StrategyWorkspacePage variant="sp2" />
    </Suspense>
  );
}
