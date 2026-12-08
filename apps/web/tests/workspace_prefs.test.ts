import { describe, expect, it } from "vitest";
import {
  DEFAULT_DESK_PANEL_ORDER,
  DEFAULT_TAB_ORDER,
  moveItemByOffset,
  normalizeOrderedIds,
  normalizeUserPreferences,
  reorderItems,
} from "../src/lib/workspacePrefs";

describe("Dynamic draggable tabs and per-user preferences", () => {
  it("reorders dragged tabs cleanly and moves offsets safely", () => {
    const reordered = reorderItems(DEFAULT_TAB_ORDER, "backtest", "overview");
    expect(reordered[0]).toBe("backtest");
    expect(reordered[1]).toBe("overview");
    expect(reordered).toHaveLength(DEFAULT_TAB_ORDER.length);

    // Unknown IDs leave ordering untouched
    expect(reorderItems(DEFAULT_TAB_ORDER, "missing", "overview")).toEqual(
      DEFAULT_TAB_ORDER
    );

    const movedDown = moveItemByOffset(DEFAULT_DESK_PANEL_ORDER, "watchlist", 1);
    expect(movedDown).toEqual(["chart", "watchlist", "order_ticket"]);

    // Clamps cleanly at edges
    expect(moveItemByOffset(DEFAULT_DESK_PANEL_ORDER, "watchlist", -1)).toEqual(
      DEFAULT_DESK_PANEL_ORDER
    );
  });

  it("normalizes tab order, protects settings tab, and deduplicates pinned stocks", () => {
    const normOrder = normalizeOrderedIds(
      ["DESK", "unknown", "journal", "desk"],
      DEFAULT_TAB_ORDER
    );
    expect(normOrder[0]).toBe("desk");
    expect(normOrder[1]).toBe("journal");
    expect(normOrder).toHaveLength(DEFAULT_TAB_ORDER.length);
    expect(normOrder).toContain("settings");
    expect(normOrder).not.toContain("derivatives");

    const prefs = normalizeUserPreferences({
      theme: "light",
      nav_layout: "top_tabs",
      hidden_tabs: ["settings", "scanner", "bogus"],
      pinned_symbol_tabs: ["tcs", "INFY", "TCS", "sbin"],
      desk_panel_order: ["order_ticket", "chart"],
    });

    expect(prefs.theme).toBe("light");
    expect(prefs.nav_layout).toBe("top_tabs");
    expect(prefs.hidden_tabs).toEqual(["scanner"]);
    expect(prefs.pinned_symbol_tabs).toEqual(["TCS", "INFY", "SBIN"]);
    expect(prefs.desk_panel_order).toEqual([
      "order_ticket",
      "chart",
      "watchlist",
    ]);
  });
});
