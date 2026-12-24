"use client";

import React, { Suspense } from "react";
import { ScreensExplorer } from "@/components/ScreensExplorer";

export default function ScreensPage() {
  return (
    <Suspense
      fallback={
        <div className="ph-card p-8 text-center text-xs text-ink-muted">
          Loading daily swing &amp; positional screens...
        </div>
      }
    >
      <ScreensExplorer />
    </Suspense>
  );
}
