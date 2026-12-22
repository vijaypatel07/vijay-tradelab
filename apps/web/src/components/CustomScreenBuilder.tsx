"use client";

import React, { useEffect, useState } from "react";
import { BookmarkPlus, Download, Plus, Trash2 } from "lucide-react";
import { cn } from "@/lib/cn";
import type { ScannerHit } from "@/types/api";

export interface SavedScreenPreset {
  id: string;
  name: string;
  logic: "AND" | "OR";
  rules: Array<{
    field: "rsi14" | "rel_volume" | "change_pct";
    op: ">" | "<";
    value: number;
  }>;
}

const STORAGE_KEY = "vtl_custom_screens_v1";

const DEFAULT_PRESETS: SavedScreenPreset[] = [
  {
    id: "swing-momentum",
    name: "Swing Momentum",
    logic: "AND",
    rules: [
      { field: "rsi14", op: ">", value: 55 },
      { field: "rel_volume", op: ">", value: 1.2 },
    ],
  },
  {
    id: "pos-pullback",
    name: "Pullback Watch",
    logic: "OR",
    rules: [
      { field: "rsi14", op: "<", value: 45 },
      { field: "change_pct", op: "<", value: -1.5 },
    ],
  },
];

function evaluateHits(hits: ScannerHit[], preset: SavedScreenPreset): ScannerHit[] {
  if (preset.rules.length === 0) return hits;
  return hits.filter((h) => {
    const checks = preset.rules.map((r) => {
      const val =
        r.field === "rsi14"
          ? Number(h.rsi14 ?? NaN)
          : r.field === "rel_volume"
            ? Number(h.rel_volume ?? NaN)
            : Number(h.change_pct ?? NaN);
      if (!Number.isFinite(val)) return false;
      return r.op === ">" ? val > r.value : val < r.value;
    });
    return preset.logic === "AND" ? checks.every(Boolean) : checks.some(Boolean);
  });
}

function exportCsv(hits: ScannerHit[], name: string) {
  const header = "Symbol,Company,Sector,Price,ChangePct,RSI14,RelVol,Trend";
  const rows = hits.map((h) =>
    [
      h.symbol,
      `"${(h.company_name || "").replace(/"/g, '""')}"`,
      `"${(h.sector || "").replace(/"/g, '""')}"`,
      h.last_price,
      h.change_pct,
      h.rsi14 ?? "",
      h.rel_volume ?? "",
      `"${h.trend_label}"`,
    ].join(",")
  );
  const blob = new Blob([[header, ...rows].join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${name.toLowerCase().replace(/[^a-z0-9]+/g, "_")}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

export function CustomScreenBuilder({ hits }: { hits: ScannerHit[] }) {
  const [presets, setPresets] = useState<SavedScreenPreset[]>(DEFAULT_PRESETS);
  const [name, setName] = useState("My Swing Filter");
  const [logic, setLogic] = useState<"AND" | "OR">("AND");
  const [rules, setRules] = useState<SavedScreenPreset["rules"]>([
    { field: "rsi14", op: ">", value: 50 },
    { field: "rel_volume", op: ">", value: 1.0 },
  ]);

  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw) as SavedScreenPreset[];
        if (Array.isArray(parsed) && parsed.length > 0) setPresets(parsed);
      }
    } catch {
      /* ignore */
    }
  }, []);

  const currentPreset: SavedScreenPreset = { id: "active", name, logic, rules };
  const matched = evaluateHits(hits, currentPreset);

  const saveCurrent = () => {
    const cleanName = name.trim() || "Custom Screen";
    const next = [
      ...presets.filter((p) => p.name !== cleanName),
      { id: `${Date.now()}`, name: cleanName, logic, rules },
    ];
    setPresets(next);
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      /* ignore */
    }
  };

  const deletePreset = (id: string) => {
    const next = presets.filter((p) => p.id !== id);
    setPresets(next);
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      /* ignore */
    }
  };

  return (
    <section className="ph-card space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="ph-kicker">Saved Screens · AND / OR Condition Groups</div>
          <h2 className="mt-0.5 text-sm font-extrabold text-ink-primary">
            Custom Swing &amp; Positional Filter Builder
          </h2>
        </div>
        <button
          type="button"
          onClick={() => exportCsv(matched, name || "scanner_results")}
          disabled={matched.length === 0}
          className="inline-flex items-center gap-1.5 rounded-lg border border-subtle bg-elevated px-2.5 py-1 text-[11px] font-semibold text-ink-secondary hover:border-brand/50 hover:text-brand disabled:opacity-40"
        >
          <Download className="h-3.5 w-3.5" />
          Export CSV ({matched.length})
        </button>
      </div>

      {/* Saved presets chips */}
      <div className="flex flex-wrap gap-1.5">
        {presets.map((p) => (
          <div
            key={p.id}
            className="inline-flex items-center gap-1 rounded-full border border-subtle bg-elevated px-2.5 py-1 text-[11px]"
          >
            <button
              type="button"
              onClick={() => {
                setName(p.name);
                setLogic(p.logic);
                setRules(p.rules);
              }}
              className="font-semibold text-ink-primary hover:text-brand"
            >
              {p.name}
            </button>
            <button
              type="button"
              onClick={() => deletePreset(p.id)}
              aria-label={`Delete ${p.name}`}
              className="text-ink-muted hover:text-bear"
            >
              <Trash2 className="h-3 w-3" />
            </button>
          </div>
        ))}
      </div>

      {/* Builder row */}
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <input
          type="text"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Screen name"
          className="input-terminal w-44 px-2.5 py-1.5 text-xs"
        />
        <select
          value={logic}
          onChange={(e) => setLogic(e.target.value as "AND" | "OR")}
          className="input-terminal px-2 py-1.5 text-xs font-bold"
        >
          <option value="AND">Match ALL (AND)</option>
          <option value="OR">Match ANY (OR)</option>
        </select>
        <button
          type="button"
          onClick={() =>
            setRules((prev) => [...prev, { field: "change_pct", op: ">", value: 1 }])
          }
          className="inline-flex items-center gap-1 rounded-lg border border-subtle bg-elevated px-2.5 py-1.5 text-[11px] font-semibold text-ink-secondary hover:text-brand"
        >
          <Plus className="h-3 w-3" /> Rule
        </button>
        <button
          type="button"
          onClick={saveCurrent}
          className="inline-flex items-center gap-1 rounded-lg bg-brand px-3 py-1.5 text-[11px] font-bold text-white hover:bg-[#175BB5]"
        >
          <BookmarkPlus className="h-3.5 w-3.5" /> Save Screen
        </button>
      </div>

      <div className="space-y-1.5">
        {rules.map((r, i) => (
          <div key={i} className="flex flex-wrap items-center gap-2 text-xs">
            <span className="w-8 font-mono text-[10px] font-bold text-ink-muted">
              {i === 0 ? "IF" : logic}
            </span>
            <select
              value={r.field}
              onChange={(e) =>
                setRules((prev) =>
                  prev.map((x, idx) =>
                    idx === i
                      ? { ...x, field: e.target.value as SavedScreenPreset["rules"][0]["field"] }
                      : x
                  )
                )
              }
              className="input-terminal px-2 py-1 text-xs"
            >
              <option value="rsi14">RSI (14)</option>
              <option value="rel_volume">Relative Volume</option>
              <option value="change_pct">Change %</option>
            </select>
            <select
              value={r.op}
              onChange={(e) =>
                setRules((prev) =>
                  prev.map((x, idx) =>
                    idx === i ? { ...x, op: e.target.value as ">" | "<" } : x
                  )
                )
              }
              className="input-terminal px-2 py-1 text-xs font-mono"
            >
              <option value=">">&gt;</option>
              <option value="<">&lt;</option>
            </select>
            <input
              type="number"
              step={0.1}
              value={r.value}
              onChange={(e) =>
                setRules((prev) =>
                  prev.map((x, idx) =>
                    idx === i ? { ...x, value: Number(e.target.value) } : x
                  )
                )
              }
              className="input-terminal num-mono w-24 px-2 py-1 text-xs"
            />
            {rules.length > 1 && (
              <button
                type="button"
                onClick={() => setRules((prev) => prev.filter((_, idx) => idx !== i))}
                className="text-ink-muted hover:text-bear"
                aria-label="Remove rule"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-1.5 border-t border-subtle pt-2.5 text-[11px]">
        <span className="font-bold text-ink-secondary">
          Matched ({matched.length} of {hits.length}):
        </span>
        {matched.slice(0, 12).map((m) => (
          <span
            key={m.symbol}
            className={cn(
              "rounded-full border px-2 py-0.5 font-mono text-[10px] font-bold",
              Number(m.change_pct) >= 0
                ? "border-emerald-500/35 bg-emerald-500/10 text-bull"
                : "border-rose-500/35 bg-rose-500/10 text-bear"
            )}
          >
            {m.symbol}
          </span>
        ))}
      </div>
    </section>
  );
}
