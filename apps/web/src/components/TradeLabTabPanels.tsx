"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import {
  ArrowDown,
  ArrowRight,
  ArrowUp,
  ArrowUpDown,
  Pencil,
  Plus,
  Wallet,
} from "lucide-react";
import { OrderStatusBadge } from "@/components/FreshnessBadge";
import { cn } from "@/lib/cn";
import { formatDateTimeIST, formatINR, formatSignedINR, toNum } from "@/lib/format";
import type {
  FundsLedgerItem,
  OrderRecord,
  PortfolioSummary,
  PositionView,
  TradeHistoryItem,
  WatchlistRecord,
} from "@/types/api";
import type { TradeLabTabId } from "@/components/TradeLabHeader";

interface TradeLabTabPanelsProps {
  tab: Exclude<TradeLabTabId, "holdings">;
  portfolio: PortfolioSummary | null;
  positions: PositionView[];
  orders: OrderRecord[];
  closedTrades: TradeHistoryItem[];
  ledger: FundsLedgerItem[];
  watchlists: WatchlistRecord[];
  onSelectSymbol: (symbol: string, exchange: "NSE" | "BSE") => void;
  onCancelOrder: (orderId: string) => void;
  onModifyOrder?: (
    orderId: string,
    payload: { quantity?: number; limit_price?: number; stop_price?: number }
  ) => Promise<void>;
  onOpenAddMoney: () => void;
}

type OrderSortKey =
  | "symbol"
  | "side"
  | "order_type"
  | "quantity"
  | "price"
  | "status"
  | "created_at";

function getOrderDisplayPrice(o: OrderRecord): number | null {
  if (o.executions && o.executions.length > 0) {
    return toNum(o.executions[0].fill_price);
  }
  if (o.limit_price !== null && o.limit_price !== undefined) {
    return toNum(o.limit_price);
  }
  if (o.stop_price !== null && o.stop_price !== undefined) {
    return toNum(o.stop_price);
  }
  return null;
}

export function TradeLabTabPanels({
  tab,
  portfolio,
  positions,
  orders,
  closedTrades,
  ledger,
  watchlists,
  onSelectSymbol,
  onCancelOrder,
  onModifyOrder,
  onOpenAddMoney,
}: TradeLabTabPanelsProps) {
  const [orderSortKey, setOrderSortKey] = useState<OrderSortKey>("created_at");
  const [orderSortDir, setOrderSortDir] = useState<"asc" | "desc">("desc");
  const [editingOrderId, setEditingOrderId] = useState<string | null>(null);
  const [editQty, setEditQty] = useState<string>("");
  const [editPrice, setEditPrice] = useState<string>("");
  const [savingOrder, setSavingOrder] = useState(false);

  const sortedOrders = useMemo(() => {
    const dir = orderSortDir === "asc" ? 1 : -1;
    return [...orders].sort((a, b) => {
      switch (orderSortKey) {
        case "symbol":
          return a.symbol.localeCompare(b.symbol) * dir;
        case "side":
          return a.side.localeCompare(b.side) * dir;
        case "order_type":
          return a.order_type.localeCompare(b.order_type) * dir;
        case "quantity":
          return (toNum(a.quantity) - toNum(b.quantity)) * dir;
        case "price":
          return ((getOrderDisplayPrice(a) ?? 0) - (getOrderDisplayPrice(b) ?? 0)) * dir;
        case "status":
          return a.status.localeCompare(b.status) * dir;
        case "created_at":
        default:
          return (
            (new Date(a.created_at).getTime() - new Date(b.created_at).getTime()) * dir
          );
      }
    });
  }, [orders, orderSortKey, orderSortDir]);

  function handleOrderSort(key: OrderSortKey) {
    if (orderSortKey === key) {
      setOrderSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setOrderSortKey(key);
      setOrderSortDir(
        key === "symbol" || key === "side" || key === "order_type" || key === "status"
          ? "asc"
          : "desc"
      );
    }
  }

  function renderOrderSortIcon(key: OrderSortKey) {
    if (orderSortKey !== key) {
      return <ArrowUpDown className="h-3 w-3 opacity-45" aria-hidden="true" />;
    }
    return orderSortDir === "asc" ? (
      <ArrowUp className="h-3 w-3 text-brand" aria-hidden="true" />
    ) : (
      <ArrowDown className="h-3 w-3 text-brand" aria-hidden="true" />
    );
  }

  function startEditOrder(o: OrderRecord) {
    setEditingOrderId(o.id);
    setEditQty(String(toNum(o.quantity)));
    const p = o.limit_price ?? o.stop_price;
    setEditPrice(p !== null && p !== undefined ? String(toNum(p)) : "");
  }

  async function saveEditOrder(o: OrderRecord) {
    if (!onModifyOrder) return;
    const qtyNum = Number(editQty);
    if (!Number.isFinite(qtyNum) || qtyNum <= 0) return;
    const payload: { quantity?: number; limit_price?: number; stop_price?: number } = {
      quantity: qtyNum,
    };
    const pxNum = Number(editPrice);
    if (Number.isFinite(pxNum) && pxNum > 0) {
      if (o.order_type === "STOP") {
        payload.stop_price = pxNum;
      } else {
        payload.limit_price = pxNum;
      }
    }
    setSavingOrder(true);
    try {
      await onModifyOrder(o.id, payload);
      setEditingOrderId(null);
    } finally {
      setSavingOrder(false);
    }
  }
  if (tab === "watchlist") {
    const items = watchlists.flatMap((w) => w.items ?? []);
    return (
      <div className="panel space-y-3 p-4">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold text-ink-primary">
            Watchlist ({items.length})
          </h3>
          <Link
            href="/watchlist"
            className="inline-flex items-center gap-1 text-xs font-semibold text-brand hover:underline"
          >
            Open full Watchlist <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
        {items.length === 0 ? (
          <p className="py-6 text-center text-xs text-ink-muted">
            No stocks in your watchlist yet. Add one from the Dashboard or open the full Watchlist.
          </p>
        ) : (
          <div className="divide-y divide-subtle">
            {items.slice(0, 20).map((it) => (
              <button
                key={`${it.symbol}-${it.exchange}`}
                type="button"
                onClick={() => onSelectSymbol(it.symbol, it.exchange)}
                className="flex w-full items-center justify-between px-2 py-2.5 text-left text-xs hover:bg-elevated/60"
              >
                <div>
                  <span className="font-mono font-bold text-ink-primary">
                    {it.symbol}
                  </span>
                  <span className="ml-2 text-[10px] text-ink-muted">
                    {it.exchange}
                  </span>
                </div>
                <span className="text-[11px] font-medium text-brand">
                  Trade →
                </span>
              </button>
            ))}
          </div>
        )}
      </div>
    );
  }

  if (tab === "positions") {
    const title = "Open Positions";
    return (
      <div className="panel space-y-3 p-4">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold text-ink-primary">
            {title} ({positions.length})
          </h3>
          <Link
            href="/holdings"
            className="inline-flex items-center gap-1 text-xs font-semibold text-brand hover:underline"
          >
            Open full Holdings <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
        {positions.length === 0 ? (
          <p className="py-6 text-center text-xs text-ink-muted">
            No open positions yet. Place a BUY order from Trade Lab to get started.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-subtle text-[10px] uppercase tracking-wider text-ink-muted">
                <tr>
                  <th className="py-2 pr-3">Symbol</th>
                  <th className="py-2 pr-3 text-right">Qty</th>
                  <th className="py-2 pr-3 text-right">Avg Price</th>
                  <th className="py-2 pr-3 text-right">LTP</th>
                  <th className="py-2 pr-3 text-right">Value</th>
                  <th className="py-2 text-right">Unrealized P&amp;L</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-subtle num-mono">
                {positions.map((p) => {
                  const pnl = toNum(p.unrealized_pnl);
                  return (
                    <tr
                      key={`${p.symbol}-${p.segment}`}
                      onClick={() => onSelectSymbol(p.symbol, p.exchange)}
                      className="cursor-pointer hover:bg-elevated/60"
                    >
                      <td className="py-2.5 pr-3 font-mono font-bold text-ink-primary">
                        {p.symbol}
                      </td>
                      <td className="py-2.5 pr-3 text-right text-ink-secondary">
                        {toNum(p.quantity)}
                      </td>
                      <td className="py-2.5 pr-3 text-right text-ink-secondary">
                        {formatINR(p.avg_entry_price)}
                      </td>
                      <td className="py-2.5 pr-3 text-right text-ink-primary">
                        {formatINR(p.current_price)}
                      </td>
                      <td className="py-2.5 pr-3 text-right text-ink-primary">
                        {formatINR(p.market_value)}
                      </td>
                      <td
                        className={cn(
                          "py-2.5 text-right font-semibold",
                          pnl > 0 ? "text-bull" : pnl < 0 ? "text-bear" : "text-ink-muted"
                        )}
                      >
                        {formatSignedINR(pnl)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    );
  }

  if (tab === "orders") {
    return (
      <div className="panel space-y-3 p-4">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold text-ink-primary">
            Orders ({orders.length})
          </h3>
          <Link
            href="/history"
            className="inline-flex items-center gap-1 text-xs font-semibold text-brand hover:underline"
          >
            Full Order History <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
        {orders.length === 0 ? (
          <p className="py-6 text-center text-xs text-ink-muted">
            No orders placed in this book yet.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-xs">
              <thead className="border-b border-subtle text-[10px] uppercase tracking-wider text-ink-muted">
                <tr>
                  <th className="py-2 pr-3">
                    <button
                      type="button"
                      onClick={() => handleOrderSort("symbol")}
                      className={cn(
                        "inline-flex items-center gap-1 uppercase transition hover:text-ink-primary",
                        orderSortKey === "symbol" && "text-ink-primary"
                      )}
                    >
                      Symbol {renderOrderSortIcon("symbol")}
                    </button>
                  </th>
                  <th className="py-2 pr-3">
                    <button
                      type="button"
                      onClick={() => handleOrderSort("side")}
                      className={cn(
                        "inline-flex items-center gap-1 uppercase transition hover:text-ink-primary",
                        orderSortKey === "side" && "text-ink-primary"
                      )}
                    >
                      Side {renderOrderSortIcon("side")}
                    </button>
                  </th>
                  <th className="py-2 pr-3">
                    <button
                      type="button"
                      onClick={() => handleOrderSort("order_type")}
                      className={cn(
                        "inline-flex items-center gap-1 uppercase transition hover:text-ink-primary",
                        orderSortKey === "order_type" && "text-ink-primary"
                      )}
                    >
                      Type {renderOrderSortIcon("order_type")}
                    </button>
                  </th>
                  <th className="py-2 pr-3 text-right">
                    <button
                      type="button"
                      onClick={() => handleOrderSort("quantity")}
                      className={cn(
                        "inline-flex items-center gap-1 uppercase transition hover:text-ink-primary",
                        orderSortKey === "quantity" && "text-ink-primary"
                      )}
                    >
                      Qty {renderOrderSortIcon("quantity")}
                    </button>
                  </th>
                  <th className="py-2 pr-3 text-right">
                    <button
                      type="button"
                      onClick={() => handleOrderSort("price")}
                      className={cn(
                        "inline-flex items-center gap-1 uppercase transition hover:text-ink-primary",
                        orderSortKey === "price" && "text-ink-primary"
                      )}
                    >
                      Price {renderOrderSortIcon("price")}
                    </button>
                  </th>
                  <th className="py-2 pr-3">
                    <button
                      type="button"
                      onClick={() => handleOrderSort("status")}
                      className={cn(
                        "inline-flex items-center gap-1 uppercase transition hover:text-ink-primary",
                        orderSortKey === "status" && "text-ink-primary"
                      )}
                    >
                      Status {renderOrderSortIcon("status")}
                    </button>
                  </th>
                  <th className="py-2 pr-3">
                    <button
                      type="button"
                      onClick={() => handleOrderSort("created_at")}
                      className={cn(
                        "inline-flex items-center gap-1 uppercase transition hover:text-ink-primary",
                        orderSortKey === "created_at" && "text-ink-primary"
                      )}
                    >
                      Time {renderOrderSortIcon("created_at")}
                    </button>
                  </th>
                  <th className="py-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-subtle">
                {sortedOrders.slice(0, 50).map((o) => {
                  const isOpen = o.status === "OPEN" || o.status === "PARTIAL";
                  const isEditing = editingOrderId === o.id;
                  const displayPrice = getOrderDisplayPrice(o);
                  return (
                    <tr key={o.id} className="hover:bg-elevated/50">
                      <td className="py-2 pr-3 font-mono font-bold text-ink-primary">
                        {o.symbol}
                      </td>
                      <td
                        className={cn(
                          "py-2 pr-3 font-semibold",
                          o.side === "BUY" ? "text-bull" : "text-bear"
                        )}
                      >
                        {o.side}
                      </td>
                      <td className="py-2 pr-3 text-ink-secondary">
                        {o.order_type}
                      </td>
                      <td className="py-2 pr-3 text-right num-mono text-ink-primary">
                        {isEditing ? (
                          <input
                            type="number"
                            min="1"
                            step="1"
                            value={editQty}
                            onChange={(e) => setEditQty(e.target.value)}
                            aria-label="Edit order quantity"
                            className="input-terminal w-16 px-1.5 py-0.5 text-right num-mono text-xs"
                          />
                        ) : (
                          toNum(o.quantity)
                        )}
                      </td>
                      <td className="py-2 pr-3 text-right num-mono text-ink-primary">
                        {isEditing && o.order_type !== "MARKET" ? (
                          <input
                            type="number"
                            min="0.05"
                            step="0.05"
                            value={editPrice}
                            onChange={(e) => setEditPrice(e.target.value)}
                            aria-label="Edit order price"
                            className="input-terminal w-24 px-1.5 py-0.5 text-right num-mono text-xs"
                          />
                        ) : displayPrice !== null ? (
                          formatINR(displayPrice)
                        ) : (
                          <span className="text-ink-muted">MKT</span>
                        )}
                      </td>
                      <td className="py-2 pr-3">
                        <OrderStatusBadge status={o.status} />
                      </td>
                      <td className="py-2 pr-3 text-[11px] text-ink-muted">
                        {formatDateTimeIST(o.created_at)}
                      </td>
                      <td className="py-2 text-right">
                        {isEditing ? (
                          <div className="inline-flex items-center gap-1">
                            <button
                              type="button"
                              disabled={savingOrder}
                              onClick={() => void saveEditOrder(o)}
                              className="rounded border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-bull hover:bg-emerald-500/25 disabled:opacity-50"
                            >
                              {savingOrder ? "..." : "Save"}
                            </button>
                            <button
                              type="button"
                              disabled={savingOrder}
                              onClick={() => setEditingOrderId(null)}
                              className="rounded border border-subtle bg-elevated px-2 py-0.5 text-[10px] font-medium text-ink-secondary hover:text-ink-primary"
                            >
                              Back
                            </button>
                          </div>
                        ) : isOpen ? (
                          <div className="inline-flex items-center gap-1">
                            {onModifyOrder && (
                              <button
                                type="button"
                                onClick={() => startEditOrder(o)}
                                className="inline-flex items-center gap-1 rounded border border-brand/40 bg-brand/10 px-2 py-0.5 text-[10px] font-semibold text-brand hover:bg-brand/20"
                              >
                                <Pencil className="h-2.5 w-2.5" aria-hidden="true" />
                                Edit
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => onCancelOrder(o.id)}
                              className="rounded border border-rose-500/40 px-2 py-0.5 text-[10px] font-semibold text-bear hover:bg-rose-500/10"
                            >
                              Cancel
                            </button>
                          </div>
                        ) : (
                          <span className="text-[10px] text-ink-muted">—</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    );
  }

  if (tab === "closed") {
    return (
      <div className="panel space-y-3 p-4">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold text-ink-primary">
            Closed Trades ({closedTrades.length})
          </h3>
          <Link
            href="/history"
            className="inline-flex items-center gap-1 text-xs font-semibold text-brand hover:underline"
          >
            Open full History <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
        {closedTrades.length === 0 ? (
          <p className="py-6 text-center text-xs text-ink-muted">
            No closed trades recorded yet.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-subtle text-[10px] uppercase tracking-wider text-ink-muted">
                <tr>
                  <th className="py-2 pr-3">Symbol</th>
                  <th className="py-2 pr-3 text-right">Qty</th>
                  <th className="py-2 pr-3 text-right">Exit Price</th>
                  <th className="py-2 pr-3 text-right">Fees</th>
                  <th className="py-2 pr-3 text-right">Net P&amp;L</th>
                  <th className="py-2">Executed</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-subtle num-mono">
                {closedTrades.slice(0, 25).map((t) => {
                  const pnl = toNum(t.realized_net_pnl);
                  return (
                    <tr key={t.trade_id} className="hover:bg-elevated/50">
                      <td className="py-2 pr-3 font-mono font-bold text-ink-primary">
                        {t.symbol}
                      </td>
                      <td className="py-2 pr-3 text-right text-ink-secondary">
                        {toNum(t.quantity)}
                      </td>
                      <td className="py-2 pr-3 text-right text-ink-primary">
                        {formatINR(t.execution_price)}
                      </td>
                      <td className="py-2 pr-3 text-right text-ink-muted">
                        {formatINR(t.charges)}
                      </td>
                      <td
                        className={cn(
                          "py-2 pr-3 text-right font-semibold",
                          pnl > 0 ? "text-bull" : pnl < 0 ? "text-bear" : "text-ink-muted"
                        )}
                      >
                        {formatSignedINR(pnl)}
                      </td>
                      <td className="py-2 text-[11px] text-ink-muted">
                        {formatDateTimeIST(t.executed_at)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    );
  }

  if (tab === "funds") {
    const available = Math.max(
      0,
      toNum(
        portfolio?.available_cash,
        toNum(portfolio?.cash_balance) - toNum(portfolio?.reserved_cash)
      )
    );
    return (
      <div className="panel space-y-4 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-500/15 text-bull">
              <Wallet className="h-4 w-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-ink-primary">
                Funds &amp; Ledger
              </h3>
              <p className="num-mono text-xs text-ink-muted">
                Available {formatINR(available, { decimals: 0 })} · Margin used{" "}
                {formatINR(toNum(portfolio?.reserved_cash), { decimals: 0 })}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onOpenAddMoney}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3.5 py-2 text-xs font-bold text-white hover:bg-emerald-400"
          >
            <Plus className="h-3.5 w-3.5" /> Add Money
          </button>
        </div>

        {ledger.length === 0 ? (
          <p className="py-4 text-center text-xs text-ink-muted">
            No ledger entries yet.
          </p>
        ) : (
          <div className="divide-y divide-subtle text-xs">
            {ledger.slice(0, 20).map((entry) => (
              <div
                key={entry.id}
                className="flex items-center justify-between py-2"
              >
                <div>
                  <span className="font-semibold text-ink-primary">
                    {entry.entry_type}
                  </span>
                  {entry.note && (
                    <span className="ml-2 text-ink-muted">{entry.note}</span>
                  )}
                </div>
                <div className="text-right num-mono">
                  <div
                    className={cn(
                      "font-semibold",
                      toNum(entry.amount) >= 0 ? "text-bull" : "text-bear"
                    )}
                  >
                    {formatSignedINR(entry.amount, 0)}
                  </div>
                  <div className="text-[10px] text-ink-muted">
                    {formatDateTimeIST(entry.created_at)}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    );
  }

  // Reports tab
  return (
    <div className="panel space-y-3 p-4">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-bold text-ink-primary">
          Performance Reports
        </h3>
        <Link
          href="/analytics"
          className="inline-flex items-center gap-1 text-xs font-semibold text-brand hover:underline"
        >
          Open full Analytics <ArrowRight className="h-3.5 w-3.5" />
        </Link>
      </div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-lg border border-subtle bg-elevated/40 p-3">
          <div className="text-[10px] uppercase tracking-wider text-ink-muted">
            Realized P&amp;L
          </div>
          <div className="num-mono mt-1 text-base font-bold text-ink-primary">
            {formatSignedINR(portfolio?.realized_pnl, 0)}
          </div>
        </div>
        <div className="rounded-lg border border-subtle bg-elevated/40 p-3">
          <div className="text-[10px] uppercase tracking-wider text-ink-muted">
            Unrealized P&amp;L
          </div>
          <div className="num-mono mt-1 text-base font-bold text-ink-primary">
            {formatSignedINR(portfolio?.unrealized_pnl, 0)}
          </div>
        </div>
        <div className="rounded-lg border border-subtle bg-elevated/40 p-3">
          <div className="text-[10px] uppercase tracking-wider text-ink-muted">
            Total Fees Paid
          </div>
          <div className="num-mono mt-1 text-base font-bold text-warn">
            {formatINR(portfolio?.total_fees_paid, { decimals: 0 })}
          </div>
        </div>
        <div className="rounded-lg border border-subtle bg-elevated/40 p-3">
          <div className="text-[10px] uppercase tracking-wider text-ink-muted">
            Return vs Start
          </div>
          <div className="num-mono mt-1 text-base font-bold text-ink-primary">
            {toNum(portfolio?.net_return_pct).toFixed(2)}%
          </div>
        </div>
      </div>
    </div>
  );
}
