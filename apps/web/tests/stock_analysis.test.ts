import { describe, expect, it } from "vitest";
import {
  compactNumberINR,
  confidenceLabel,
  factorBarWidth,
  formatEntryZone,
  formatOptionalPct,
  scoreTone,
  verdictLabel,
  verdictTone,
} from "@/lib/stockAnalysis";

describe("stock analysis formatting helpers", () => {
  it("labels and tones verdicts consistently", () => {
    expect(verdictLabel("FAVORABLE")).toBe("Favorable to BUY");
    expect(verdictLabel("WAIT")).toBe("WAIT — not yet");
    expect(verdictLabel("NOT_FAVORABLE")).toBe("NOT favorable — avoid");
    expect(verdictTone("FAVORABLE")).toBe("bull");
    expect(verdictTone("WAIT")).toBe("warn");
    expect(verdictTone("NOT_FAVORABLE")).toBe("bear");
  });

  it("maps scores to tones and clamped bar widths", () => {
    expect(scoreTone("72.5")).toBe("bull");
    expect(scoreTone("55")).toBe("warn");
    expect(scoreTone("30")).toBe("bear");
    expect(scoreTone(null)).toBe("neutral");
    expect(factorBarWidth("74.4")).toBe(74);
    expect(factorBarWidth("140")).toBe(100);
    expect(factorBarWidth("-5")).toBe(0);
    expect(factorBarWidth(null)).toBe(0);
  });

  it("describes confidence levels", () => {
    expect(confidenceLabel(85)).toBe("High");
    expect(confidenceLabel(60)).toBe("Medium");
    expect(confidenceLabel(35)).toBe("Low");
    expect(confidenceLabel(Number.NaN)).toBe("Unknown");
  });

  it("formats entry zones and Indian compact market caps", () => {
    expect(formatEntryZone("100", "110.5")).toBe("₹100.00 – ₹110.50");
    expect(compactNumberINR("250000000000")).toBe("₹25,000.00 Cr");
    expect(compactNumberINR("150000")).toBe("₹1.50 L");
    expect(compactNumberINR(null)).toBe("—");
  });

  it("formats optional metrics and percentages with dashes for missing data", () => {
    expect(formatOptionalPct("12.34")).toBe("+12.3%");
    expect(formatOptionalPct("-4.5")).toBe("-4.5%");
    expect(formatOptionalPct(null)).toBe("—");
  });
});
