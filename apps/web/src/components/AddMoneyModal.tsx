"use client";

import React, { useState } from "react";
import { CheckCircle2, Loader2, Wallet, X } from "lucide-react";
import { useWorkspace } from "@/context/WorkspaceContext";
import { quantApi } from "@/lib/api";
import { formatCompactINR, formatINR } from "@/lib/format";

const QUICK_AMOUNTS = [25000, 50000, 100000, 500000];

interface AddMoneyModalProps {
  open: boolean;
  onClose: () => void;
  onSuccess?: (message: string) => void;
}

export function formatBookDisplayName(name: string | null | undefined): string {
  const raw = String(name || "").trim();
  if (!raw) return "My Book";
  return raw
    .replace(/\s*\([^)]*\)\s*/g, " ")
    .replace(/\bPaper\s+Book\b/gi, "Book")
    .replace(/\s{2,}/g, " ")
    .trim();
}

export function AddMoneyModal({ open, onClose, onSuccess }: AddMoneyModalProps) {
  const { activePortfolio, activePortfolioId, refreshPortfolios } = useWorkspace();
  const [amountInput, setAmountInput] = useState("50000");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  if (!open) return null;

  const currentCash =
    activePortfolio?.available_cash ?? activePortfolio?.cash_balance ?? 0;

  async function handleAdd(e: React.FormEvent) {
    e.preventDefault();
    if (!activePortfolioId) {
      setError("Please select or create a book first.");
      return;
    }
    const amt = Number(amountInput);
    if (!Number.isFinite(amt) || amt <= 0) {
      setError("Enter a valid amount greater than ₹0.");
      return;
    }
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      await quantApi.adjustFunds(activePortfolioId, {
        entry_type: "DEPOSIT",
        amount: amt,
        note: note.trim() || "Added funds",
      });
      await refreshPortfolios();
      const msg = `Added ${formatINR(amt)} to ${formatBookDisplayName(activePortfolio?.name)}.`;
      setSuccess(msg);
      setNote("");
      onSuccess?.(msg);
      setTimeout(() => {
        setSuccess(null);
        onClose();
      }, 900);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add funds.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-[80] flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="Add Money"
      onClick={(e) => {
        if (e.target === e.currentTarget && !busy) onClose();
      }}
    >
      <div className="panel w-full max-w-sm p-4 shadow-2xl space-y-3.5">
        <div className="flex items-center justify-between border-b border-subtle pb-2.5">
          <div className="flex items-center gap-2">
            <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-emerald-500/15 text-bull">
              <Wallet className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-ink-primary">Add Money</h2>
              <p className="text-[10px] text-ink-muted">
                {formatBookDisplayName(activePortfolio?.name)} · Balance{" "}
                <span className="num-mono font-semibold text-ink-secondary">
                  {formatCompactINR(currentCash)}
                </span>
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            aria-label="Close Add Money modal"
            className="rounded p-1 text-ink-muted hover:bg-elevated hover:text-ink-primary"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleAdd} className="space-y-3">
          <div>
            <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
              Quick Add
            </div>
            <div className="grid grid-cols-4 gap-1.5">
              {QUICK_AMOUNTS.map((preset) => {
                const active = Number(amountInput) === preset;
                return (
                  <button
                    key={preset}
                    type="button"
                    onClick={() => setAmountInput(String(preset))}
                    className={
                      active
                        ? "rounded-md border border-emerald-500/60 bg-emerald-500/20 py-1.5 text-[11px] font-bold text-bull"
                        : "rounded-md border border-subtle bg-elevated py-1.5 text-[11px] font-medium text-ink-secondary hover:border-brand/50 hover:text-ink-primary"
                    }
                  >
                    +₹{preset >= 100000 ? `${preset / 100000}L` : `${preset / 1000}k`}
                  </button>
                );
              })}
            </div>
          </div>

          <div>
            <label
              htmlFor="add-money-amount"
              className="mb-1 block text-[10px] font-semibold uppercase tracking-wider text-ink-muted"
            >
              Custom Amount (₹)
            </label>
            <input
              id="add-money-amount"
              type="number"
              min={1}
              step={100}
              value={amountInput}
              onChange={(e) => setAmountInput(e.target.value)}
              placeholder="Enter amount"
              className="input-terminal w-full py-2 font-mono text-sm font-semibold"
              required
            />
          </div>

          <div>
            <label
              htmlFor="add-money-note"
              className="mb-1 block text-[10px] font-semibold uppercase tracking-wider text-ink-muted"
            >
              Note (optional)
            </label>
            <input
              id="add-money-note"
              type="text"
              maxLength={120}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="e.g. Monthly top-up"
              className="input-terminal w-full py-1.5 text-xs"
            />
          </div>

          {error && (
            <div className="rounded border border-rose-500/40 bg-rose-500/10 px-2.5 py-1.5 text-[11px] text-bear">
              {error}
            </div>
          )}

          {success && (
            <div className="flex items-center gap-1.5 rounded border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1.5 text-[11px] text-bull">
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
              {success}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              disabled={busy}
              className="rounded border border-subtle bg-elevated px-3 py-1.5 text-xs font-medium text-ink-secondary hover:text-ink-primary"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded bg-emerald-500 px-4 py-1.5 text-xs font-bold text-slate-950 hover:bg-emerald-400 disabled:opacity-60"
            >
              {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              Add {Number(amountInput) > 0 ? formatCompactINR(Number(amountInput)) : "Money"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
