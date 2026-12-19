import { describe, expect, it } from "vitest";
import {
  computePopoverPosition,
  samePopoverPosition,
  type PopoverRect,
} from "@/lib/popoverPosition";

function rect(left: number, top: number, width = 20, height = 20): PopoverRect {
  return { left, top, width, height, right: left + width, bottom: top + height };
}

describe("computePopoverPosition", () => {
  it("opens below the trigger when there is room", () => {
    const pos = computePopoverPosition({
      trigger: rect(400, 100),
      popover: { width: 280, height: 120 },
      viewport: { width: 1200, height: 800 },
    });
    expect(pos.placement).toBe("bottom");
    expect(pos.top).toBe(128);
    expect(pos.left).toBe(270); // centered on trigger
    expect(pos.align).toBe("center");
  });

  it("flips above the trigger near the bottom edge", () => {
    const pos = computePopoverPosition({
      trigger: rect(400, 760),
      popover: { width: 280, height: 120 },
      viewport: { width: 1200, height: 800 },
    });
    expect(pos.placement).toBe("top");
    expect(pos.top).toBe(632); // 760 - 8 - 120
  });

  it("clamps against the right and left viewport edges", () => {
    const right = computePopoverPosition({
      trigger: rect(1170, 100),
      popover: { width: 280, height: 120 },
      viewport: { width: 1200, height: 800 },
    });
    expect(right.left).toBe(908); // 1200 - 12 - 280

    const left = computePopoverPosition({
      trigger: rect(0, 100),
      popover: { width: 280, height: 120 },
      viewport: { width: 1200, height: 800 },
    });
    expect(left.left).toBe(12);
  });

  it("respects explicit start and end alignment", () => {
    const start = computePopoverPosition({
      trigger: rect(400, 100),
      popover: { width: 280, height: 120 },
      viewport: { width: 1200, height: 800 },
      preferredAlign: "start",
    });
    expect(start.left).toBe(400);
    expect(start.align).toBe("start");

    const end = computePopoverPosition({
      trigger: rect(400, 100),
      popover: { width: 280, height: 120 },
      viewport: { width: 1200, height: 800 },
      preferredAlign: "end",
    });
    expect(end.left).toBe(140);
    expect(end.align).toBe("end");
  });

  it("centers horizontally on compact mobile viewports", () => {
    const pos = computePopoverPosition({
      trigger: rect(300, 80),
      popover: { width: 304, height: 140 },
      viewport: { width: 360, height: 740 },
    });
    expect(pos.left).toBe(28); // (360 - 304) / 2
    expect(pos.align).toBe("center");
  });

  it("caps width and height and keeps the popover inside a short viewport", () => {
    const pos = computePopoverPosition({
      trigger: rect(50, 400),
      popover: { width: 800, height: 900 },
      viewport: { width: 320, height: 480 },
    });
    expect(pos.maxHeight).toBe(456); // 480 - 2 * 12
    expect(pos.top).toBe(12);
    expect(pos.left).toBe(12);
  });

  it("honors a preferred side when it fits but flips when it does not", () => {
    const preferredBottom = computePopoverPosition({
      trigger: rect(400, 100),
      popover: { width: 280, height: 120 },
      viewport: { width: 1200, height: 800 },
      preferredSide: "top",
    });
    // Top has insufficient room (100 - 8 - 12 = 80 < 120), so it flips below.
    expect(preferredBottom.placement).toBe("bottom");

    const preferredTop = computePopoverPosition({
      trigger: rect(400, 700),
      popover: { width: 280, height: 120 },
      viewport: { width: 1200, height: 800 },
      preferredSide: "bottom",
    });
    // Bottom has insufficient room (800 - 720 - 8 - 12 = 60 < 120), so it flips above.
    expect(preferredTop.placement).toBe("top");
  });

  it("supports custom offset and margin", () => {
    const pos = computePopoverPosition({
      trigger: rect(400, 100),
      popover: { width: 200, height: 100 },
      viewport: { width: 1200, height: 800 },
      offset: 16,
      margin: 24,
    });
    expect(pos.top).toBe(136); // 100 + 20 + 16
  });

  it("compares positions reliably", () => {
    const base = computePopoverPosition({
      trigger: rect(400, 100),
      popover: { width: 280, height: 120 },
      viewport: { width: 1200, height: 800 },
    });
    expect(samePopoverPosition(base, { ...base })).toBe(true);
    expect(samePopoverPosition(base, { ...base, top: base.top + 2 })).toBe(false);
    expect(samePopoverPosition(base, null)).toBe(false);
    expect(samePopoverPosition(null, null)).toBe(true);
  });
});
