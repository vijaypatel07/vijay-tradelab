import { describe, expect, it } from "vitest";
import {
  CONTEXTUAL_HELP_LIBRARY,
  EXPLAIN_LIBRARY,
  HELP_LIBRARY,
  getHelpEntry,
} from "@/lib/helpContent";

describe("help content registry", () => {
  it("merges explain and contextual topics without key collisions", () => {
    const explainKeys = Object.keys(EXPLAIN_LIBRARY);
    const contextualKeys = Object.keys(CONTEXTUAL_HELP_LIBRARY);
    const overlap = contextualKeys.filter((key) => explainKeys.includes(key));
    expect(overlap).toEqual([]);
    expect(Object.keys(HELP_LIBRARY)).toHaveLength(
      explainKeys.length + contextualKeys.length
    );
  });

  it("keeps every help entry short, complete, and readable", () => {
    for (const [key, entry] of Object.entries(HELP_LIBRARY)) {
      expect(entry.title.trim().length, `${key} title`).toBeGreaterThanOrEqual(2);
      expect(entry.title.length, `${key} title length`).toBeLessThanOrEqual(48);
      expect(entry.summary.trim().length, `${key} summary`).toBeGreaterThanOrEqual(20);
      expect(entry.summary.length, `${key} summary length`).toBeLessThanOrEqual(300);
    }
  });

  it("returns the requested entry", () => {
    expect(getHelpEntry("dash_portfolio_value").title).toBe("Holdings Market Value");
    expect(getHelpEntry("rsi").title).toBe("RSI (14)");
    expect(getHelpEntry("backtest_r_multiple").formula).toBeUndefined();
    expect(getHelpEntry("sharpe").formula).toContain("Risk-Free");
  });
});
