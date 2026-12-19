"use client";

import React, { useEffect, useState } from "react";
import { X } from "lucide-react";
import { HelpTip } from "@/components/HelpTip";
import { useWorkspace } from "@/context/WorkspaceContext";
import type { ChargeProfile, Exchange } from "@/types/api";

export function PortfolioCreateModal({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const { createPortfolio } = useWorkspace();
  const [name, setName] = useState("NSE Core Sandbox");
  const [market, setMarket] = useState<Exchange>("NSE");
  const [initialCapital, setInitialCapital] = useState("100000");
  const [chargeProfile, setChargeProfile] = useState<ChargeProfile>("NSE_CNC");
  const [maxTradeRiskPct, setMaxTradeRiskPct] = useState("1.0");
  const [dailyLossLimitPct, setDailyLossLimitPct] = useState("3.0");
  const [maxSectorPct, setMaxSectorPct] = useState("35.0");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape" && !submitting) onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKey);
    };
  }, [open, onClose, submitting]);

  if (!open) return null;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const cap = Number(initialCapital);
    const risk = Number(maxTradeRiskPct);
    const dailyCap = Number(dailyLossLimitPct);
    const sectorCap = Number(maxSectorPct);
    if (!name.trim() || name.trim().length < 2) {
      setError("Portfolio name must be at least 2 characters.");
      return;
    }
    if (!Number.isFinite(cap) || cap < 1000 || cap > 1_000_000_000) {
      setError("Initial capital must be between ₹1,000 and ₹100 Cr.");
      return;
    }
    if (!Number.isFinite(risk) || risk <= 0 || risk > 25) {
      setError("Max risk per trade must be between 0.1% and 25%.");
      return;
    }
    if (!Number.isFinite(dailyCap) || dailyCap <= 0 || dailyCap > 50) {
      setError("Daily loss cap must be between 0.5% and 50%.");
      return;
    }
    if (!Number.isFinite(sectorCap) || sectorCap <= 0 || sectorCap > 100) {
      setError("Sector cap must be between 5% and 100%.");
      return;
    }
    setSubmitting(true);
    try {
      await createPortfolio({
        name: name.trim(),
        market,
        initial_capital: cap,
        charge_profile: chargeProfile,
        max_trade_risk_pct: risk,
        daily_loss_limit_pct: dailyCap,
        max_sector_exposure_pct: sectorCap,
      });
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create portfolio.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="portfolio-create-title"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget && !submitting) onClose();
      }}
    >
      <div className="panel w-full max-w-md max-h-[90vh] overflow-y-auto p-5 shadow-2xl">
        <div className="mb-4 flex items-center justify-between border-b border-subtle pb-3">
          <div>
            <h2 id="portfolio-create-title" className="text-sm font-semibold text-ink-primary">
              Create Virtual Portfolio
            </h2>
            <p className="text-[11px] text-ink-muted">
              100% virtual INR ledger · Strict NSE fee & risk guards
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-ink-muted hover:bg-elevated hover:text-ink-primary"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3 text-xs">
          <div>
            <label className="mb-1 block font-medium text-ink-secondary">
              Portfolio Name
            </label>
            <input
              type="text"
              aria-label="Portfolio name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="input-terminal w-full px-3 py-2"
              placeholder="e.g. Swing CNC Book"
              required
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <div className="mb-1 flex items-center gap-1">
                <label className="font-medium leading-tight text-ink-secondary">
                  Initial Capital (₹)
                </label>
                <HelpTip topic="portfolio_initial_capital" />
              </div>
              <input
                type="number"
                aria-label="Initial capital in Indian rupees"
                step="1000"
                min="1000"
                value={initialCapital}
                onChange={(e) => setInitialCapital(e.target.value)}
                className="input-terminal num-mono w-full px-3 py-2"
                required
              />
            </div>

            <div>
              <div className="mb-1 flex items-center gap-1">
                <label className="font-medium leading-tight text-ink-secondary">
                  Exchange
                </label>
                <HelpTip topic="portfolio_exchange" />
              </div>
              <select
                aria-label="Preferred exchange"
                value={market}
                onChange={(e) => setMarket(e.target.value as Exchange)}
                className="input-terminal w-full px-3 py-2"
              >
                <option value="NSE">NSE (Default)</option>
                <option value="BSE">BSE</option>
              </select>
            </div>
          </div>

          <div>
            <div className="mb-1 flex items-center gap-1">
              <label className="font-medium leading-tight text-ink-secondary">
                Default Charge Profile
              </label>
              <HelpTip topic="settings_default_segment" />
            </div>
            <select
              aria-label="Fee profile"
              value={chargeProfile}
              onChange={(e) => setChargeProfile(e.target.value as ChargeProfile)}
              className="input-terminal w-full px-3 py-2"
            >
              <option value="NSE_CNC">NSE_CNC (Delivery · 0 Brokerage + 0.1% STT)</option>
              <option value="NSE_MIS">NSE_MIS (Intraday · ₹20/0.03% + 0.025% STT)</option>
              <option value="RAW">RAW (Zero-Fee Math Isolation)</option>
            </select>
          </div>

          <div className="grid grid-cols-3 gap-2">
            <div>
              <div className="mb-1 flex items-center gap-1">
                <label className="min-w-0 text-[11px] font-medium leading-tight text-ink-secondary">
                  Max Risk/Trade %
                </label>
                <HelpTip topic="portfolio_max_risk_trade" />
              </div>
              <input
                type="number"
                aria-label="Maximum risk per trade percent"
                step="0.25"
                min="0.1"
                max="25"
                value={maxTradeRiskPct}
                onChange={(e) => setMaxTradeRiskPct(e.target.value)}
                className="input-terminal num-mono w-full px-2.5 py-1.5"
              />
            </div>
            <div>
              <div className="mb-1 flex items-center gap-1">
                <label className="min-w-0 text-[11px] font-medium leading-tight text-ink-secondary">
                  Daily Loss Cap %
                </label>
                <HelpTip topic="portfolio_daily_loss_cap" />
              </div>
              <input
                type="number"
                aria-label="Daily loss limit percent"
                step="0.5"
                min="0.5"
                max="50"
                value={dailyLossLimitPct}
                onChange={(e) => setDailyLossLimitPct(e.target.value)}
                className="input-terminal num-mono w-full px-2.5 py-1.5"
              />
            </div>
            <div>
              <div className="mb-1 flex items-center gap-1">
                <label className="min-w-0 text-[11px] font-medium leading-tight text-ink-secondary">
                  Sector Cap %
                </label>
                <HelpTip topic="portfolio_sector_cap" />
              </div>
              <input
                type="number"
                aria-label="Maximum sector exposure percent"
                step="5"
                min="5"
                max="100"
                value={maxSectorPct}
                onChange={(e) => setMaxSectorPct(e.target.value)}
                className="input-terminal num-mono w-full px-2.5 py-1.5"
              />
            </div>
          </div>

          {error && (
            <div className="rounded border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-bear">
              {error}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded border border-subtle px-3 py-1.5 text-ink-secondary hover:bg-elevated"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rounded bg-brand px-4 py-1.5 font-semibold text-slate-950 transition hover:opacity-90 disabled:opacity-50"
            >
              {submitting ? "Creating..." : "Create Portfolio"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
