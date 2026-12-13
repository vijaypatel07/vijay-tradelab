import type { Exchange, Segment } from "@/types/api";

function roundMoney(value: number): number {
  return Math.round((value + Number.EPSILON) * 100) / 100;
}

function requiredBuyCash(
  quantity: number,
  fillPrice: number,
  segment: Segment,
  exchange: Exchange
): number {
  const turnover = roundMoney(quantity * fillPrice);
  if (segment === "RAW") return turnover;

  const exchangeRate = exchange === "BSE" ? 0.0000375 : 0.0000297;
  const brokerage = segment === "MIS"
    ? roundMoney(Math.min(20, turnover * 0.0003))
    : 0;
  const stt = segment === "CNC" ? roundMoney(turnover * 0.001) : 0;
  const stampDuty = roundMoney(
    turnover * (segment === "CNC" ? 0.00015 : 0.00003)
  );
  const exchangeFee = roundMoney(turnover * exchangeRate);
  const sebiFee = roundMoney(turnover * 0.000002);
  const gst = roundMoney((brokerage + exchangeFee + sebiFee) * 0.18);
  const fees = roundMoney(
    brokerage + stt + stampDuty + exchangeFee + sebiFee + gst
  );
  return roundMoney(turnover + fees);
}

export function estimateMaxAffordableShares({
  availableCash,
  referencePrice,
  fillPrice,
  segment,
  exchange,
}: {
  availableCash: number;
  referencePrice: number;
  fillPrice?: number;
  segment: Segment;
  exchange: Exchange;
}): number {
  if (
    !Number.isFinite(availableCash) ||
    availableCash <= 0 ||
    !Number.isFinite(referencePrice) ||
    referencePrice <= 0
  ) {
    return 0;
  }

  const estimatedFillPrice =
    Number.isFinite(fillPrice) && fillPrice !== undefined && fillPrice > 0
      ? fillPrice
      : referencePrice;
  let low = 0;
  let high = Math.floor(availableCash / estimatedFillPrice) + 1;
  while (low < high) {
    const mid = Math.ceil((low + high) / 2);
    if (
      requiredBuyCash(mid, estimatedFillPrice, segment, exchange) <=
      availableCash
    ) {
      low = mid;
    } else {
      high = mid - 1;
    }
  }
  return low;
}

export function estimateBuyCashRequired({
  quantity,
  fillPrice,
  segment,
  exchange,
}: {
  quantity: number;
  fillPrice: number;
  segment: Segment;
  exchange: Exchange;
}): number {
  if (
    !Number.isFinite(quantity) ||
    quantity <= 0 ||
    !Number.isFinite(fillPrice) ||
    fillPrice <= 0
  ) {
    return 0;
  }
  return requiredBuyCash(Math.floor(quantity), fillPrice, segment, exchange);
}
