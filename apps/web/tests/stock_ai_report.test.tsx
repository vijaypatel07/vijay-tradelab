import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { HorizonCard, StockAIReport } from "@/components/StockAIReport";
import type { HorizonSuggestion } from "@/types/api";

const FAVORABLE_SWING: HorizonSuggestion = {
  horizon: "SWING",
  horizon_label: "Swing · 3–15 trading days",
  verdict: "FAVORABLE",
  favorable_to_buy: true,
  score: "74.50",
  confidence: 82,
  summary: "Favorable to BUY for swing.",
  entry_low: "100.00",
  entry_high: "105.00",
  stop_loss: "95.00",
  target_1: "120.00",
  target_2: "130.00",
  risk_reward: "2.00",
  risk_pct: "7.32",
  reward_pct: "17.07",
  reasons: ["Uptrend above EMA20/50/200.", "Volume confirms the move."],
  risks: ["RSI is elevated."],
  llm_summary: "Grounded narrative summary.",
};

describe("StockAIReport", () => {
  it("renders the collapsed analyst panel with run button and help topics", () => {
    const html = renderToStaticMarkup(
      <StockAIReport symbol="RELIANCE" exchange="NSE" />
    );
    expect(html).toContain("AI Stock Analyst");
    expect(html).toContain("Run AI Analysis");
    expect(html).toContain("RELIANCE");
    expect(html).toContain("Swing (3–15 trading days)");
    expect(html).toContain("Positional (3–12 months)");
    expect(html).toContain('data-help-tip="trigger"');
    expect(html).not.toContain("Favorable to BUY");
  });

  it("renders a horizon suggestion card with verdict, levels, reasons and risks", () => {
    const html = renderToStaticMarkup(
      <HorizonCard
        suggestion={FAVORABLE_SWING}
        icon={<span />}
        iconTone="bull"
      />
    );
    expect(html).toContain("Swing · 3–15 trading days");
    expect(html).toContain("Favorable to BUY");
    expect(html).toContain("75/100");
    expect(html).toContain("82% · High");
    expect(html).toContain("₹100.00 – ₹105.00");
    expect(html).toContain("₹95.00");
    expect(html).toContain("₹120.00");
    expect(html).toContain("1 : 2.00");
    expect(html).toContain("Grounded narrative summary.");
    expect(html).toContain("Uptrend above EMA20/50/200.");
    expect(html).toContain("RSI is elevated.");
  });

  it("shows wait/avoid copy without a buy bias for non-favorable verdicts", () => {
    const html = renderToStaticMarkup(
      <HorizonCard
        suggestion={{
          ...FAVORABLE_SWING,
          verdict: "WAIT",
          favorable_to_buy: false,
          score: "52.00",
          summary: "Mixed / neutral setup for swing.",
          llm_summary: null,
        }}
        icon={<span />}
        iconTone="warn"
      />
    );
    expect(html).toContain("WAIT — not yet");
    expect(html).toContain("No buy bias");
    expect(html).not.toContain("Favorable to BUY");
  });
});
