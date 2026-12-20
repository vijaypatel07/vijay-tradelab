"use client";

import React, { Suspense } from "react";
import { Sp1ScreenerPanel } from "@/components/Sp1ScreenerPanel";

export default function Sp1Page() {
  return (
    <Suspense
      fallback={
        <div className="panel p-8 text-center text-xs text-ink-muted">
          Loading S&amp;P1 · AI Stock Analyst Screener...
        </div>
      }
    >
      <Sp1ScreenerPanel />
    </Suspense>
  );
}
