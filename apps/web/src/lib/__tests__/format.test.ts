import { describe, expect, it } from "vitest";
import {
  calculateRiskPositionQty,
  calculateRiskReward,
  csvEscape,
  formatINR,
  formatPct,
  formatSignedINR,
  toNum,
  validateOrderInput,
} from "../format";

describe("format & numeric helpers", () => {
  it("parses Decimal strings and numbers safely", () => {
    expect(toNum("124500.50")).toBe(124500.5);
    expect(toNum(42.25)).toBe(42.25);
    expect(toNum(null, 10)).toBe(10);
    expect(toNum("not-a-number", 5)).toBe(5);
  });

  it("formats Indian Rupee amounts in en-IN Lakh/Crore notation", () => {
    expect(formatINR("124500.50")).toBe("₹1,24,500.50");
    expect(formatINR(-2500)).toBe("-₹2,500.00");
    expect(formatSignedINR(1250)).toBe("+₹1,250.00");
    expect(formatSignedINR(-420.5)).toBe("-₹420.50");
    expect(formatSignedINR(0)).toBe("₹0.00");
  });

  it("formats signed percentages cleanly", () => {
    expect(formatPct("2.345")).toBe("+2.35%");
    expect(formatPct(-1.5)).toBe("-1.50%");
    expect(formatPct(0)).toBe("0.00%");
  });

  it("escapes CSV cells containing commas or quotes", () => {
    expect(csvEscape("RELIANCE")).toBe("RELIANCE");
    expect(csvEscape('Bought "breakout", good volume')).toBe(
      '"Bought ""breakout"", good volume"'
    );
  });
});

describe("risk & order validation helpers", () => {
  it("calculates Risk:Reward accurately for BUY and SELL setups", () => {
    const buySetup = calculateRiskReward("BUY", 1000, 950, 1125);
    expect(buySetup.isValid).toBe(true);
    expect(buySetup.riskPerShare).toBe(50);
    expect(buySetup.rewardPerShare).toBe(125);
    expect(buySetup.ratio).toBe(2.5);

    const invalidBuy = calculateRiskReward("BUY", 1000, 1020, 1100);
    expect(invalidBuy.isValid).toBe(false);

    const sellSetup = calculateRiskReward("SELL", 500, 525, 425);
    expect(sellSetup.isValid).toBe(true);
    expect(sellSetup.ratio).toBe(3);
  });

  it("calculates risk-based share quantity from portfolio equity", () => {
    const sized = calculateRiskPositionQty(100000, 1.0, 2500, 2450);
    expect(sized.riskBudgetInr).toBe(1000);
    expect(sized.riskPerShare).toBe(50);
    expect(sized.qty).toBe(20);
  });

  it("validates LIMIT, STOP, and SL/Target direction constraints", () => {
    const badLimit = validateOrderInput({
      symbol: "TCS",
      side: "BUY",
      orderType: "LIMIT",
      quantity: 10,
      limitPrice: 0,
    });
    expect(badLimit.valid).toBe(false);
    expect(badLimit.errors.length).toBeGreaterThan(0);

    const badSl = validateOrderInput({
      symbol: "INFY",
      side: "BUY",
      orderType: "MARKET",
      quantity: 5,
      referencePrice: 1500,
      plannedSl: 1550,
    });
    expect(badSl.valid).toBe(false);

    const goodOrder = validateOrderInput({
      symbol: "HDFCBANK",
      side: "BUY",
      orderType: "LIMIT",
      quantity: 10,
      limitPrice: 1650,
      plannedSl: 1600,
      plannedTarget: 1750,
      maxFillPct: 50,
    });
    expect(goodOrder.valid).toBe(true);
    expect(goodOrder.errors).toHaveLength(0);
  });
});
