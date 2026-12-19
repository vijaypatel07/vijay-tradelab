"use client";

import React, {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { HelpCircle, X } from "lucide-react";
import { cn } from "@/lib/cn";
import {
  getHelpEntry,
  type HelpTopicKey,
} from "@/lib/helpContent";
import {
  computePopoverPosition,
  samePopoverPosition,
  type PopoverAlignPreference,
  type PopoverPosition,
  type PopoverSidePreference,
} from "@/lib/popoverPosition";

const HELP_OPEN_EVENT = "vtl:help-tip-open";
const HOVER_CLOSE_DELAY_MS = 120;

const useIsomorphicLayoutEffect =
  typeof window !== "undefined" ? useLayoutEffect : useEffect;

export interface HelpTipTriggerProps {
  title: string;
  body: string;
  formula?: string;
  ariaLabel?: string;
  align?: PopoverAlignPreference;
  side?: PopoverSidePreference;
  className?: string;
  buttonClassName?: string;
}

export interface HelpTipProps {
  topic: HelpTopicKey;
  align?: PopoverAlignPreference;
  side?: PopoverSidePreference;
  className?: string;
  buttonClassName?: string;
  ariaLabel?: string;
}

/**
 * Low-level help popover with a (?) trigger. Supports hover, click, keyboard
 * focus, outside-click dismissal, Escape dismissal, viewport-aware
 * positioning, and a portal so it is never clipped by parent containers.
 */
export function HelpTipTrigger({
  title,
  body,
  formula,
  ariaLabel,
  align = "auto",
  side = "auto",
  className,
  buttonClassName,
}: HelpTipTriggerProps) {
  const rawId = useId();
  const popoverId = `help-tip-${rawId.replace(/[^a-zA-Z0-9_-]/g, "")}`;
  const titleId = `${popoverId}-title`;
  const bodyId = `${popoverId}-body`;

  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const popoverRef = useRef<HTMLDivElement | null>(null);
  const closeTimerRef = useRef<number | null>(null);
  const suppressFocusOpenRef = useRef(false);
  const openRef = useRef(false);
  const pinnedRef = useRef(false);

  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [position, setPosition] = useState<PopoverPosition | null>(null);

  const cancelScheduledClose = useCallback(() => {
    if (closeTimerRef.current !== null) {
      window.clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
    }
  }, []);

  const closeTip = useCallback(
    (restoreFocus = false) => {
      cancelScheduledClose();
      openRef.current = false;
      pinnedRef.current = false;
      setOpen(false);
      setPinned(false);
      setPosition(null);

      if (restoreFocus && triggerRef.current) {
        suppressFocusOpenRef.current = true;
        triggerRef.current.focus();
        // If the trigger was already focused, focus() fires no event; clear
        // the guard on the next microtask either way.
        queueMicrotask(() => {
          suppressFocusOpenRef.current = false;
        });
      }
    },
    [cancelScheduledClose]
  );

  const openTip = useCallback(
    (pin: boolean) => {
      cancelScheduledClose();
      if (pin) {
        pinnedRef.current = true;
        setPinned(true);
      }
      if (!openRef.current) {
        openRef.current = true;
        setOpen(true);
        if (typeof window !== "undefined") {
          window.dispatchEvent(
            new CustomEvent(HELP_OPEN_EVENT, { detail: popoverId })
          );
        }
      }
    },
    [cancelScheduledClose, popoverId]
  );

  const scheduleHoverClose = useCallback(() => {
    if (pinnedRef.current) return;
    cancelScheduledClose();
    closeTimerRef.current = window.setTimeout(() => {
      closeTimerRef.current = null;
      if (!pinnedRef.current) closeTip();
    }, HOVER_CLOSE_DELAY_MS);
  }, [cancelScheduledClose, closeTip]);

  // Only one help popover is open at a time.
  useEffect(() => {
    function onOtherOpen(event: Event) {
      if ((event as CustomEvent<string>).detail !== popoverId) {
        closeTip();
      }
    }
    window.addEventListener(HELP_OPEN_EVENT, onOtherOpen);
    return () => window.removeEventListener(HELP_OPEN_EVENT, onOtherOpen);
  }, [closeTip, popoverId]);

  const updatePosition = useCallback(() => {
    const triggerEl = triggerRef.current;
    const popoverEl = popoverRef.current;
    if (!triggerEl || !popoverEl) return;

    const triggerRect = triggerEl.getBoundingClientRect();
    const popoverRect = popoverEl.getBoundingClientRect();
    const next = computePopoverPosition({
      trigger: {
        top: triggerRect.top,
        left: triggerRect.left,
        right: triggerRect.right,
        bottom: triggerRect.bottom,
        width: triggerRect.width,
        height: triggerRect.height,
      },
      popover: { width: popoverRect.width, height: popoverRect.height },
      viewport: { width: window.innerWidth, height: window.innerHeight },
      preferredSide: side,
      preferredAlign: align,
    });
    setPosition((prev) => (samePopoverPosition(prev, next) ? prev : next));
  }, [align, side]);

  // Measure and place the popover before the browser paints it.
  useIsomorphicLayoutEffect(() => {
    if (!open) return;
    updatePosition();
  }, [open, updatePosition]);

  // Keep the popover anchored while scrolling, resizing, or when its content
  // changes height.
  useEffect(() => {
    if (!open) return;

    let rafId = 0;
    const scheduleUpdate = () => {
      if (rafId) return;
      rafId = window.requestAnimationFrame(() => {
        rafId = 0;
        updatePosition();
      });
    };
    const onScroll = () => {
      const triggerEl = triggerRef.current;
      if (triggerEl) {
        const rect = triggerEl.getBoundingClientRect();
        if (rect.bottom < 0 || rect.top > window.innerHeight) {
          closeTip();
          return;
        }
      }
      scheduleUpdate();
    };

    window.addEventListener("resize", scheduleUpdate);
    window.addEventListener("scroll", onScroll, true);

    let observer: ResizeObserver | null = null;
    if (typeof ResizeObserver !== "undefined" && popoverRef.current) {
      observer = new ResizeObserver(scheduleUpdate);
      observer.observe(popoverRef.current);
    }

    return () => {
      if (rafId) window.cancelAnimationFrame(rafId);
      window.removeEventListener("resize", scheduleUpdate);
      window.removeEventListener("scroll", onScroll, true);
      observer?.disconnect();
    };
  }, [closeTip, open, updatePosition]);

  // Clicking outside closes the popover.
  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: PointerEvent) {
      const target = event.target as Node | null;
      if (!target) return;
      if (
        triggerRef.current?.contains(target) ||
        popoverRef.current?.contains(target)
      ) {
        return;
      }
      closeTip();
    }
    document.addEventListener("pointerdown", onPointerDown, true);
    return () =>
      document.removeEventListener("pointerdown", onPointerDown, true);
  }, [closeTip, open]);

  // Escape closes the popover without closing a parent modal/palette.
  useEffect(() => {
    if (!open) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      const focusInTip =
        popoverRef.current?.contains(document.activeElement) ||
        triggerRef.current === document.activeElement;
      closeTip(focusInTip);
    }
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [closeTip, open]);

  useEffect(() => cancelScheduledClose, [cancelScheduledClose]);

  function handleTriggerClick(event: React.MouseEvent<HTMLButtonElement>) {
    event.preventDefault();
    event.stopPropagation();
    if (pinnedRef.current) {
      closeTip();
      return;
    }
    openTip(true);
  }

  function handleTriggerFocus() {
    if (suppressFocusOpenRef.current) {
      suppressFocusOpenRef.current = false;
      return;
    }
    if (!openRef.current) openTip(false);
  }

  function handleTriggerBlur(event: React.FocusEvent<HTMLButtonElement>) {
    const next = event.relatedTarget as Node | null;
    if (next && popoverRef.current?.contains(next)) return;
    closeTip();
  }

  const triggerLabel = ariaLabel ?? `More information: ${title}`;
  const portalTarget = typeof document !== "undefined" ? document.body : null;

  return (
    <>
      <span
        draggable={false}
        onDragStart={(event) => event.preventDefault()}
        className={cn(
          "inline-flex shrink-0 items-center align-middle print:hidden",
          className
        )}
      >
        <button
          ref={triggerRef}
          type="button"
          draggable={false}
          aria-label={triggerLabel}
          aria-haspopup="dialog"
          aria-expanded={open}
          aria-controls={open ? popoverId : undefined}
          aria-describedby={open ? bodyId : undefined}
          data-help-tip="trigger"
          onClick={handleTriggerClick}
          onPointerEnter={(event) => {
            if (event.pointerType === "mouse" || event.pointerType === "pen") {
              openTip(false);
            }
          }}
          onPointerLeave={(event) => {
            if (event.pointerType === "mouse" || event.pointerType === "pen") {
              scheduleHoverClose();
            }
          }}
          onFocus={handleTriggerFocus}
          onBlur={handleTriggerBlur}
          className={cn(
            "relative inline-flex h-[18px] w-[18px] touch-manipulation items-center justify-center rounded-full border border-subtle bg-elevated text-ink-muted transition hover:border-brand hover:text-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand focus-visible:ring-offset-1 focus-visible:ring-offset-canvas active:scale-95 after:absolute after:-inset-1.5 after:content-[''] [@media(pointer:coarse)]:after:-inset-2.5",
            open && "border-brand bg-surface text-brand",
            buttonClassName
          )}
        >
          <HelpCircle className="h-3 w-3" aria-hidden="true" />
        </button>
      </span>

      {open &&
        portalTarget &&
        createPortal(
          <div
            ref={popoverRef}
            id={popoverId}
            role="dialog"
            aria-modal="false"
            aria-labelledby={titleId}
            tabIndex={-1}
            data-help-tip="popover"
            data-pinned={pinned ? "true" : "false"}
            onClick={(event) => event.stopPropagation()}
            onMouseDown={(event) => event.stopPropagation()}
            onPointerDown={(event) => event.stopPropagation()}
            onBlur={(event) => {
              const next = event.relatedTarget as Node | null;
              if (
                next &&
                (popoverRef.current?.contains(next) ||
                  triggerRef.current?.contains(next))
              ) {
                return;
              }
              closeTip();
            }}
            onPointerEnter={(event) => {
              if (
                event.pointerType === "mouse" ||
                event.pointerType === "pen"
              ) {
                cancelScheduledClose();
              }
            }}
            onPointerLeave={(event) => {
              if (
                event.pointerType === "mouse" ||
                event.pointerType === "pen"
              ) {
                scheduleHoverClose();
              }
            }}
            style={{
              top: position?.top ?? 0,
              left: position?.left ?? 0,
              maxHeight: position?.maxHeight,
              visibility: position ? "visible" : "hidden",
            }}
            className="fixed z-[120] w-[min(19rem,calc(100vw-1.5rem))] overflow-y-auto rounded-xl border border-subtle bg-surface p-3 text-left text-xs text-ink-secondary shadow-2xl outline-none print:hidden"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="flex min-w-0 items-center gap-1.5">
                <HelpCircle
                  className="h-3.5 w-3.5 shrink-0 text-brand"
                  aria-hidden="true"
                />
                <span
                  id={titleId}
                  className="text-[11.5px] font-semibold leading-snug text-ink-primary"
                >
                  {title}
                </span>
              </div>
              <button
                type="button"
                onClick={() => closeTip(true)}
                aria-label="Close help"
                className="-mr-1 -mt-1 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-ink-muted transition hover:bg-elevated hover:text-ink-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
            <p id={bodyId} className="mt-1.5 leading-relaxed">{body}</p>
            {formula && (
              <div className="mt-2 rounded-lg border border-subtle bg-elevated px-2.5 py-1.5 font-mono text-[10px] leading-relaxed text-brand">
                {formula}
              </div>
            )}
          </div>,
          portalTarget
        )}
    </>
  );
}

/**
 * Always-on contextual help icon. Pass a key from CONTEXTUAL_HELP_LIBRARY
 * (or EXPLAIN_LIBRARY) in src/lib/helpContent.ts.
 */
export function HelpTip({
  topic,
  align,
  side,
  className,
  buttonClassName,
  ariaLabel,
}: HelpTipProps) {
  const entry = getHelpEntry(topic);
  return (
    <HelpTipTrigger
      title={entry.title}
      body={entry.summary}
      formula={entry.formula}
      align={align}
      side={side}
      className={className}
      buttonClassName={buttonClassName}
      ariaLabel={ariaLabel}
    />
  );
}
