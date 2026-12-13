import { describe, expect, it } from "vitest";
import {
  calculateRiskReward,
  csvEscape,
  formatCompactINR,
  formatHoldingDuration,
  formatINR,
  formatPct,
  formatSignedINR,
  generateIdempotencyKey,
  toNum,
  validateOrderInput,
} from "@/lib/format";
import {
  estimateBuyCashRequired,
  estimateMaxAffordableShares,
} from "@/lib/orderAffordability";

describe("toNum", () => {
  it("parses backend Decimal strings and numbers safely with fallback guards", () => {
    expect(toNum("2540.75")).toBe(2540.75);
    expect(toNum(1500)).toBe(1500);
    expect(toNum(null, 42)).toBe(42);
    expect(toNum(undefined, 99)).toBe(99);
    expect(toNum("", 10)).toBe(10);
    expect(toNum("invalid-decimal", 5)).toBe(5);
    expect(toNum(Number.NaN, 0)).toBe(0);
    expect(toNum(Number.POSITIVE_INFINITY, -1)).toBe(-1);
  });
});

describe("Indian Rupee (INR) formatting", () => {
  it("formats Lakh/Crore en-IN comma grouping accurately", () => {
    expect(formatINR(124500.5)).toBe("₹1,24,500.50");
    expect(formatINR("10000000")).toBe("₹1,00,00,000.00");
    expect(formatINR(-420.5)).toBe("-₹420.50");
    expect(formatINR(1500, { decimals: 0, showSymbol: false })).toBe("1,500");
  });

  it("formats signed INR and compact Cr/L values cleanly", () => {
    expect(formatSignedINR(1250)).toBe("+₹1,250.00");
    expect(formatSignedINR("-420.50")).toBe("-₹420.50");
    expect(formatSignedINR(0)).toBe("₹0.00");

    expect(formatCompactINR(12500000)).toBe("₹1.25 Cr");
    expect(formatCompactINR(-250000)).toBe("-₹2.50 L");
    expect(formatCompactINR(9500)).toBe("₹9,500");
  });

  it("formats percentages cleanly", () => {
    expect(formatPct("2.35")).toBe("+2.35%");
    expect(formatPct(-1.5)).toBe("-1.50%");
    expect(formatPct(0)).toBe("0.00%");
    expect(formatPct(3.2, { signed: false, decimals: 1 })).toBe("3.2%");
  });
});

describe("validateOrderInput", () => {
  it("accepts valid CNC/MIS MARKET, LIMIT, and STOP setups", () => {
    const marketBuy = validateOrderInput({
      symbol: "RELIANCE",
      side: "BUY",
      orderType: "MARKET",
      quantity: 10,
      referencePrice: 2500,
      plannedSl: 2450,
      plannedTarget: 2625,
      maxFillPct: 100,
    });
    expect(marketBuy.valid).toBe(true);
    expect(marketBuy.errors).toEqual([]);

    const limitBuy = validateOrderInput({
      symbol: "TCS",
      side: "BUY",
      orderType: "LIMIT",
      quantity: 5,
      limitPrice: 3750,
      plannedSl: 3680,
      plannedTarget: 3900,
      maxFillPct: 50,
    });
    expect(limitBuy.valid).toBe(true);
    expect(limitBuy.errors).toEqual([]);

    const stopSell = validateOrderInput({
      symbol: "INFY",
      side: "SELL",
      orderType: "STOP",
      quantity: 12,
      stopPrice: 1580,
      plannedSl: 1620,
      plannedTarget: 1500,
    });
    expect(stopSell.valid).toBe(true);
    expect(stopSell.errors).toEqual([]);
  });

  it("rejects zero/negative quantity, empty symbol, and missing LIMIT/STOP prices", () => {
    const emptySymZeroQty = validateOrderInput({
      symbol: "   ",
      side: "BUY",
      orderType: "MARKET",
      quantity: 0,
    });
    expect(emptySymZeroQty.valid).toBe(false);
    expect(emptySymZeroQty.errors).toContain("Select a valid NSE/BSE ticker symbol.");
    expect(emptySymZeroQty.errors).toContain("Quantity must be greater than 0.");

    const missingLimit = validateOrderInput({
      symbol: "RELIANCE",
      side: "BUY",
      orderType: "LIMIT",
      quantity: 5,
      limitPrice: null,
    });
    expect(missingLimit.valid).toBe(false);
    expect(missingLimit.errors).toContain(
      "Limit price must be greater than ₹0 for LIMIT orders."
    );

    const missingStop = validateOrderInput({
      symbol: "RELIANCE",
      side: "SELL",
      orderType: "STOP",
      quantity: 5,
      stopPrice: 0,
    });
    expect(missingStop.valid).toBe(false);
    expect(missingStop.errors).toContain(
      "Stop trigger price must be greater than ₹0 for STOP orders."
    );

    const badFillPct = validateOrderInput({
      symbol: "RELIANCE",
      side: "BUY",
      orderType: "MARKET",
      quantity: 5,
      maxFillPct: 120,
    });
    expect(badFillPct.valid).toBe(false);
    expect(badFillPct.errors).toContain("Max fill % must be between 1 and 100.");
  });

  it("rejects invalid directional stop-loss and target levels for BUY and SELL", () => {
    const buyInvalidSlTarget = validateOrderInput({
      symbol: "HDFCBANK",
      side: "BUY",
      orderType: "LIMIT",
      quantity: 10,
      limitPrice: 1700,
      plannedSl: 1700,
      plannedTarget: 1680,
    });
    expect(buyInvalidSlTarget.valid).toBe(false);
    expect(buyInvalidSlTarget.errors).toContain(
      "For BUY orders, Planned Stop Loss must be below entry price."
    );
    expect(buyInvalidSlTarget.errors).toContain(
      "For BUY orders, Planned Target must be above entry price."
    );

    const sellInvalidSlTarget = validateOrderInput({
      symbol: "SBIN",
      side: "SELL",
      orderType: "MARKET",
      quantity: 20,
      referencePrice: 800,
      plannedSl: 790,
      plannedTarget: 820,
    });
    expect(sellInvalidSlTarget.valid).toBe(false);
    expect(sellInvalidSlTarget.errors).toContain(
      "For SELL orders, Planned Stop Loss must be above entry price."
    );
    expect(sellInvalidSlTarget.errors).toContain(
      "For SELL orders, Planned Target must be below entry price."
    );
  });
});

describe("order affordability", () => {
  it("finds the largest affordable quantity including delivery fees", () => {
    const max = estimateMaxAffordableShares({
      availableCash: 10_000,
      referencePrice: 1_000,
      segment: "CNC",
      exchange: "NSE",
    });

    expect(max).toBe(9);
    expect(
      estimateBuyCashRequired({
        quantity: max,
        fillPrice: 1_000,
        segment: "CNC",
        exchange: "NSE",
      })
    ).toBeLessThanOrEqual(10_000);
    expect(
      estimateBuyCashRequired({
        quantity: max + 1,
        fillPrice: 1_000,
        segment: "CNC",
        exchange: "NSE",
      })
    ).toBeGreaterThan(10_000);
  });

  it("accounts for MIS brokerage and returns zero when one share is unaffordable", () => {
    expect(
      estimateBuyCashRequired({
        quantity: 100,
        fillPrice: 1_000,
        segment: "MIS",
        exchange: "NSE",
      })
    ).toBeGreaterThan(100_000);
    expect(
      estimateMaxAffordableShares({
        availableCash: 500,
        referencePrice: 1_000,
        segment: "CNC",
        exchange: "NSE",
      })
    ).toBe(0);
  });
});

describe("R:R helpers", () => {
  it("computes Risk:Reward ratios for valid and invalid BUY/SELL setups", () => {
    expect(calculateRiskReward("BUY", 1000, 980, 1060)).toEqual({
      riskPerShare: 20,
      rewardPerShare: 60,
      ratio: 3,
      isValid: true,
    });
    expect(calculateRiskReward("SELL", 1000, 1020, 950)).toEqual({
      riskPerShare: 20,
      rewardPerShare: 50,
      ratio: 2.5,
      isValid: true,
    });

    const invalidBuy = calculateRiskReward("BUY", 1000, 1010, 1050);
    expect(invalidBuy.isValid).toBe(false);
    expect(invalidBuy.ratio).toBe(0);

    expect(calculateRiskReward("BUY", 0, 980, 1050)).toEqual({
      riskPerShare: 0,
      rewardPerShare: 0,
      ratio: 0,
      isValid: false,
    });
  });

  it("escapes CSV cells safely and generates distinct idempotency keys", () => {
    expect(csvEscape('RELIANCE, "EQ"')).toBe('"RELIANCE, ""EQ"""');
    expect(csvEscape(null)).toBe("");

    const k1 = generateIdempotencyKey();
    const k2 = generateIdempotencyKey();
    expect(k1.length).toBeGreaterThanOrEqual(8);
    expect(k1).not.toBe(k2);
  });

  it("validates STOP_LIMIT orders and formats positional holding duration", () => {
    const missingPrices = validateOrderInput({
      symbol: "TCS",
      side: "BUY",
      orderType: "STOP_LIMIT",
      quantity: 5,
      stopPrice: null,
      limitPrice: 0,
    });
    expect(missingPrices.valid).toBe(false);
    expect(missingPrices.errors).toContain(
      "Stop trigger price must be greater than ₹0 for STOP_LIMIT orders."
    );
    expect(missingPrices.errors).toContain(
      "Limit price must be greater than ₹0 for STOP_LIMIT orders."
    );

    const validStopLimit = validateOrderInput({
      symbol: "TCS",
      side: "BUY",
      orderType: "STOP_LIMIT",
      quantity: 5,
      stopPrice: 3820,
      limitPrice: 3850,
      plannedSl: 3700,
      plannedTarget: 4100,
    });
    expect(validStopLimit.valid).toBe(true);

    const dur = formatHoldingDuration(90, 6);
    expect(dur.progressPct).toBe(50);
    expect(dur.targetLabel).toBe("6 months goal");
    expect(dur.statusText).toContain("50%");

    const flex = formatHoldingDuration(0, null);
    expect(flex.heldLabel).toBe("Opened today");
    expect(flex.targetLabel).toBeNull();
  });
});
