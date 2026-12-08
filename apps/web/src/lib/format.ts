import type { DecimalValue, OrderSide, OrderType } from "@/types/api";

/**
 * Safely parse backend Decimal strings or numbers into finite JS numbers.
 */
export function toNum(value: DecimalValue | null | undefined, fallback = 0): number {
  if (value === null || value === undefined || value === "") {
    return fallback;
  }
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

/**
 * Format Indian Rupees using authentic en-IN Lakh/Crore comma grouping (e.g. ₹1,24,500.50).
 */
export function formatINR(
  value: DecimalValue | null | undefined,
  options: { decimals?: number; showSymbol?: boolean } = {}
): string {
  const { decimals = 2, showSymbol = true } = options;
  const num = toNum(value, 0);
  const absFormatted = new Intl.NumberFormat("en-IN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(Math.abs(num));
  const prefix = num < 0 ? "-" : "";
  const symbol = showSymbol ? "₹" : "";
  return `${prefix}${symbol}${absFormatted}`;
}

/**
 * Format signed INR P&L (+₹1,250.00 / -₹420.50).
 */
export function formatSignedINR(
  value: DecimalValue | null | undefined,
  decimals = 2
): string {
  const num = toNum(value, 0);
  if (Math.abs(num) < 1e-9) {
    return formatINR(0, { decimals });
  }
  const sign = num > 0 ? "+" : "-";
  const formatted = formatINR(Math.abs(num), { decimals, showSymbol: true });
  return `${sign}${formatted}`;
}

/**
 * Format large Indian Rupee amounts cleanly in Cr / L for compact KPI subtitles.
 */
export function formatCompactINR(value: DecimalValue | null | undefined): string {
  const num = toNum(value, 0);
  const abs = Math.abs(num);
  const sign = num < 0 ? "-" : "";
  if (abs >= 1e7) {
    return `${sign}₹${(abs / 1e7).toFixed(2)} Cr`;
  }
  if (abs >= 1e5) {
    return `${sign}₹${(abs / 1e5).toFixed(2)} L`;
  }
  return formatINR(num, { decimals: 0 });
}

/**
 * Format percentage values cleanly with optional explicit '+' prefix.
 */
export function formatPct(
  value: DecimalValue | null | undefined,
  options: { signed?: boolean; decimals?: number } = {}
): string {
  const { signed = true, decimals = 2 } = options;
  const num = toNum(value, 0);
  const sign = signed && num > 0 ? "+" : num < 0 ? "-" : "";
  return `${sign}${Math.abs(num).toFixed(decimals)}%`;
}

export function formatNumber(
  value: DecimalValue | null | undefined,
  decimals = 2
): string {
  const num = toNum(value, 0);
  return new Intl.NumberFormat("en-IN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(num);
}

/**
 * Format ISO timestamp into Asia/Kolkata (IST) for NSE traders.
 */
export function formatDateTimeIST(
  isoString: string | null | undefined,
  options: { includeSeconds?: boolean; dateOnly?: boolean } = {}
): string {
  if (!isoString) return "—";
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return isoString;
  if (options.dateOnly) {
    return new Intl.DateTimeFormat("en-IN", {
      timeZone: "Asia/Kolkata",
      day: "2-digit",
      month: "short",
      year: "numeric",
    }).format(date);
  }
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    second: options.includeSeconds ? "2-digit" : undefined,
    hour12: false,
  }).format(date);
}

export interface RiskRewardResult {
  riskPerShare: number;
  rewardPerShare: number;
  ratio: number;
  isValid: boolean;
}

/**
 * Compute planned Risk:Reward ratio for BUY or SELL setups.
 */
export function calculateRiskReward(
  side: OrderSide,
  entryPrice: number,
  stopLoss: number,
  target: number
): RiskRewardResult {
  if (
    !Number.isFinite(entryPrice) ||
    !Number.isFinite(stopLoss) ||
    !Number.isFinite(target) ||
    entryPrice <= 0 ||
    stopLoss <= 0 ||
    target <= 0
  ) {
    return { riskPerShare: 0, rewardPerShare: 0, ratio: 0, isValid: false };
  }

  const riskPerShare = side === "BUY" ? entryPrice - stopLoss : stopLoss - entryPrice;
  const rewardPerShare = side === "BUY" ? target - entryPrice : entryPrice - target;

  if (riskPerShare <= 0 || rewardPerShare <= 0) {
    return {
      riskPerShare: Math.max(0, riskPerShare),
      rewardPerShare: Math.max(0, rewardPerShare),
      ratio: 0,
      isValid: false,
    };
  }

  return {
    riskPerShare: Number(riskPerShare.toFixed(2)),
    rewardPerShare: Number(rewardPerShare.toFixed(2)),
    ratio: Number((rewardPerShare / riskPerShare).toFixed(2)),
    isValid: true,
  };
}

export interface RiskPositionSizeResult {
  qty: number;
  riskBudgetInr: number;
  riskPerShare: number;
}

/**
 * Position sizer: shares = floor((equity * riskPct / 100) / |entry - stopLoss|).
 */
export function calculateRiskPositionQty(
  equity: number,
  riskPct: number,
  entryPrice: number,
  stopLoss: number
): RiskPositionSizeResult {
  if (
    !Number.isFinite(equity) ||
    !Number.isFinite(riskPct) ||
    !Number.isFinite(entryPrice) ||
    !Number.isFinite(stopLoss) ||
    equity <= 0 ||
    riskPct <= 0 ||
    entryPrice <= 0 ||
    stopLoss <= 0
  ) {
    return { qty: 0, riskBudgetInr: 0, riskPerShare: 0 };
  }

  const riskPerShare = Math.abs(entryPrice - stopLoss);
  if (riskPerShare <= 0.0001) {
    return { qty: 0, riskBudgetInr: 0, riskPerShare: 0 };
  }

  const riskBudgetInr = (equity * riskPct) / 100;
  const qty = Math.floor(riskBudgetInr / riskPerShare);
  return {
    qty: Math.max(0, qty),
    riskBudgetInr: Number(riskBudgetInr.toFixed(2)),
    riskPerShare: Number(riskPerShare.toFixed(2)),
  };
}

export interface OrderValidationInput {
  symbol: string;
  side: OrderSide;
  orderType: OrderType;
  quantity: number;
  limitPrice?: number | null;
  stopPrice?: number | null;
  plannedSl?: number | null;
  plannedTarget?: number | null;
  referencePrice?: number | null;
  maxFillPct?: number;
  isClosingLong?: boolean;
}

export function validateOrderInput(input: OrderValidationInput): {
  valid: boolean;
  errors: string[];
} {
  const errors: string[] = [];
  if (!input.symbol || !input.symbol.trim()) {
    errors.push("Select a valid NSE/BSE ticker symbol.");
  }
  if (!Number.isFinite(input.quantity) || input.quantity <= 0) {
    errors.push("Quantity must be greater than 0.");
  }
  if (input.orderType === "LIMIT") {
    if (!input.limitPrice || !Number.isFinite(input.limitPrice) || input.limitPrice <= 0) {
      errors.push("Limit price must be greater than ₹0 for LIMIT orders.");
    }
  }
  if (input.orderType === "STOP") {
    if (!input.stopPrice || !Number.isFinite(input.stopPrice) || input.stopPrice <= 0) {
      errors.push("Stop trigger price must be greater than ₹0 for STOP orders.");
    }
  }
  if (input.orderType === "STOP_LIMIT") {
    if (!input.stopPrice || !Number.isFinite(input.stopPrice) || input.stopPrice <= 0) {
      errors.push("Stop trigger price must be greater than ₹0 for STOP_LIMIT orders.");
    }
    if (!input.limitPrice || !Number.isFinite(input.limitPrice) || input.limitPrice <= 0) {
      errors.push("Limit price must be greater than ₹0 for STOP_LIMIT orders.");
    }
  }
  if (input.maxFillPct !== undefined) {
    if (!Number.isFinite(input.maxFillPct) || input.maxFillPct <= 0 || input.maxFillPct > 100) {
      errors.push("Max fill % must be between 1 and 100.");
    }
  }

  const entryRef =
    (input.orderType === "LIMIT" || input.orderType === "STOP_LIMIT") && input.limitPrice
      ? input.limitPrice
      : input.orderType === "STOP" && input.stopPrice
        ? input.stopPrice
        : input.referencePrice ?? 0;

  if (entryRef > 0 && input.plannedSl && input.plannedSl > 0 && !input.isClosingLong) {
    if (input.side === "BUY" && input.plannedSl >= entryRef) {
      errors.push("For BUY orders, Planned Stop Loss must be below entry price.");
    }
    if (input.side === "SELL" && input.plannedSl <= entryRef) {
      errors.push("For SELL orders, Planned Stop Loss must be above entry price.");
    }
  }

  if (entryRef > 0 && input.plannedTarget && input.plannedTarget > 0 && !input.isClosingLong) {
    if (input.side === "BUY" && input.plannedTarget <= entryRef) {
      errors.push("For BUY orders, Planned Target must be above entry price.");
    }
    if (input.side === "SELL" && input.plannedTarget >= entryRef) {
      errors.push("For SELL orders, Planned Target must be below entry price.");
    }
  }

  return { valid: errors.length === 0, errors };
}

/**
 * Generate a unique idempotency key for safe duplicate-order protection.
 */
export function generateIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  const rand = Math.random().toString(36).slice(2, 10);
  return `ord-${Date.now().toString(36)}-${rand}`;
}

export function csvEscape(value: unknown): string {
  const str = value === null || value === undefined ? "" : String(value);
  if (/[",\n\r]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export function downloadCSV(
  filename: string,
  headers: string[],
  rows: Array<Array<unknown>>
): void {
  if (typeof window === "undefined") return;
  const lines = [
    headers.map(csvEscape).join(","),
    ...rows.map((row) => row.map(csvEscape).join(",")),
  ];
  const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.setAttribute("download", filename);
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

/**
 * Format positional holding duration cleanly, comparing days held vs intended months target.
 */
export function formatHoldingDuration(
  daysHeld: number | null | undefined,
  intendedMonths: number | null | undefined
): {
  heldLabel: string;
  targetLabel: string | null;
  progressPct: number;
  statusText: string;
} {
  const days = Math.max(0, Number(daysHeld ?? 0));
  const heldLabel =
    days >= 30
      ? `${(days / 30).toFixed(1)} mo (${days}d)`
      : days === 0
        ? "Opened today"
        : `${days} day${days === 1 ? "" : "s"}`;

  if (!intendedMonths || intendedMonths <= 0) {
    return {
      heldLabel,
      targetLabel: null,
      progressPct: 0,
      statusText: "Flexible positional horizon",
    };
  }

  const targetDays = intendedMonths * 30;
  const progressPct = Math.min(100, Math.round((days / targetDays) * 100));
  const targetLabel = `${intendedMonths} month${intendedMonths === 1 ? "" : "s"} goal`;
  const statusText =
    days >= targetDays
      ? `Reached ${intendedMonths}m target (${days}d held)`
      : `${progressPct}% of ${intendedMonths}m target`;
  return { heldLabel, targetLabel, progressPct, statusText };
}
