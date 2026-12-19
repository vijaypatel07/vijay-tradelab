import { toNum } from "@/lib/format";
import type { AnalysisVerdict, DecimalValue } from "@/types/api";

export const VERDICT_LABELS: Record<AnalysisVerdict, string> = {
  FAVORABLE: "Favorable to BUY",
  WAIT: "WAIT — not yet",
  NOT_FAVORABLE: "NOT favorable — avoid",
};

export type ScoreTone = "bull" | "warn" | "bear" | "neutral";

export function verdictLabel(verdict: AnalysisVerdict): string {
  return VERDICT_LABELS[verdict] ?? verdict;
}

export function verdictTone(verdict: AnalysisVerdict): ScoreTone {
  if (verdict === "FAVORABLE") return "bull";
  if (verdict === "NOT_FAVORABLE") return "bear";
  return "warn";
}

export function scoreTone(score: DecimalValue | null | undefined): ScoreTone {
  if (score === null || score === undefined || score === "") return "neutral";
  const n = toNum(score, -1);
  if (n < 0) return "neutral";
  if (n >= 60) return "bull";
  if (n >= 40) return "warn";
  return "bear";
}

export function factorBarWidth(score: DecimalValue | null | undefined): number {
  if (score === null || score === undefined || score === "") return 0;
  const n = toNum(score, 0);
  return Math.max(0, Math.min(100, Math.round(n)));
}

export function confidenceLabel(confidence: number): string {
  if (!Number.isFinite(confidence)) return "Unknown";
  if (confidence >= 75) return "High";
  if (confidence >= 50) return "Medium";
  return "Low";
}

export function formatEntryZone(
  low: DecimalValue | null | undefined,
  high: DecimalValue | null | undefined
): string {
  const l = toNum(low, 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  const h = toNum(high, 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return `₹${l} – ₹${h}`;
}

export function compactNumberINR(
  value: DecimalValue | null | undefined
): string {
  if (value === null || value === undefined || value === "") return "—";
  const n = toNum(value, NaN);
  if (!Number.isFinite(n)) return "—";
  const abs = Math.abs(n);
  const fmt = (v: number) =>
    new Intl.NumberFormat("en-IN", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(v);
  if (abs >= 1e7) return `₹${fmt(n / 1e7)} Cr`;
  if (abs >= 1e5) return `₹${fmt(n / 1e5)} L`;
  return `₹${fmt(n)}`;
}

export function formatOptionalNumber(
  value: DecimalValue | null | undefined,
  suffix = ""
): string {
  if (value === null || value === undefined || value === "") return "—";
  const n = toNum(value, NaN);
  if (!Number.isFinite(n)) return "—";
  return `${n.toFixed(2)}${suffix}`;
}

export function formatOptionalPct(
  value: DecimalValue | null | undefined,
  signed = true
): string {
  if (value === null || value === undefined || value === "") return "—";
  const n = toNum(value, NaN);
  if (!Number.isFinite(n)) return "—";
  const sign = signed && n > 0 ? "+" : "";
  return `${sign}${n.toFixed(1)}%`;
}
