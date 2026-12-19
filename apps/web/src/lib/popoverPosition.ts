export type PopoverSide = "top" | "bottom";
export type PopoverAlign = "start" | "center" | "end";
export type PopoverSidePreference = "auto" | PopoverSide;
export type PopoverAlignPreference = "auto" | PopoverAlign;

export interface PopoverRect {
  top: number;
  left: number;
  right: number;
  bottom: number;
  width: number;
  height: number;
}

export interface ComputePopoverPositionArgs {
  trigger: PopoverRect;
  popover: { width: number; height: number };
  viewport: { width: number; height: number };
  preferredSide?: PopoverSidePreference;
  preferredAlign?: PopoverAlignPreference;
  /** Gap in px between the trigger and the popover. */
  offset?: number;
  /** Minimum gap in px between the popover and the viewport edges. */
  margin?: number;
  /** Viewports at or below this width center the popover horizontally. */
  compactBreakpoint?: number;
}

export interface PopoverPosition {
  top: number;
  left: number;
  placement: PopoverSide;
  align: PopoverAlign;
  maxHeight: number;
}

export const DEFAULT_POPOVER_OFFSET = 8;
export const DEFAULT_POPOVER_MARGIN = 12;
export const DEFAULT_COMPACT_BREAKPOINT = 480;

function clamp(value: number, min: number, max: number): number {
  if (max < min) return min;
  return Math.min(Math.max(value, min), max);
}

/**
 * Computes fixed-position coordinates for a help popover anchored to a trigger.
 * Pure function so it can be unit-tested without a DOM.
 */
export function computePopoverPosition({
  trigger,
  popover,
  viewport,
  preferredSide = "auto",
  preferredAlign = "auto",
  offset = DEFAULT_POPOVER_OFFSET,
  margin = DEFAULT_POPOVER_MARGIN,
  compactBreakpoint = DEFAULT_COMPACT_BREAKPOINT,
}: ComputePopoverPositionArgs): PopoverPosition {
  const viewportWidth = Math.max(0, viewport.width);
  const viewportHeight = Math.max(0, viewport.height);

  const availableWidth = Math.max(0, viewportWidth - margin * 2);
  const availableHeight = Math.max(0, viewportHeight - margin * 2);
  const popoverWidth = Math.min(Math.max(0, popover.width), availableWidth);
  const maxHeight = availableHeight;
  const popoverHeight = Math.min(Math.max(0, popover.height), maxHeight);

  const spaceAbove = trigger.top - offset - margin;
  const spaceBelow = viewportHeight - trigger.bottom - offset - margin;
  const fitsAbove = spaceAbove >= popoverHeight;
  const fitsBelow = spaceBelow >= popoverHeight;

  let placement: PopoverSide;
  if (preferredSide === "top") {
    placement = fitsAbove || (!fitsBelow && spaceAbove >= spaceBelow) ? "top" : "bottom";
  } else if (preferredSide === "bottom") {
    placement = fitsBelow || (!fitsAbove && spaceBelow >= spaceAbove) ? "bottom" : "top";
  } else {
    placement = fitsBelow || (!fitsAbove && spaceBelow >= spaceAbove) ? "bottom" : "top";
  }

  const unclampedTop =
    placement === "bottom"
      ? trigger.bottom + offset
      : trigger.top - offset - popoverHeight;
  const top = clamp(unclampedTop, margin, viewportHeight - margin - popoverHeight);

  const isCompact = viewportWidth <= compactBreakpoint;
  let align: PopoverAlign =
    preferredAlign === "auto" ? "center" : preferredAlign;
  let left: number;

  if (isCompact && preferredAlign === "auto") {
    align = "center";
    left = Math.max(margin, (viewportWidth - popoverWidth) / 2);
  } else {
    if (align === "start") {
      left = trigger.left;
    } else if (align === "end") {
      left = trigger.right - popoverWidth;
    } else {
      left = trigger.left + trigger.width / 2 - popoverWidth / 2;
    }
    left = clamp(left, margin, viewportWidth - margin - popoverWidth);
  }

  return { top, left, placement, align, maxHeight };
}

export function samePopoverPosition(
  a: PopoverPosition | null,
  b: PopoverPosition | null
): boolean {
  if (a === b) return true;
  if (!a || !b) return false;
  return (
    Math.abs(a.top - b.top) < 0.5 &&
    Math.abs(a.left - b.left) < 0.5 &&
    a.placement === b.placement &&
    a.align === b.align &&
    Math.abs(a.maxHeight - b.maxHeight) < 0.5
  );
}
