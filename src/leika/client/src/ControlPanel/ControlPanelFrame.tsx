// The desktop control panel. Docked to an edge it is part of the window
// chrome and the canvas gives up its width; dragged out by its header it
// floats over the canvas. Its side edges resize it, dragged or focused and
// moved with the arrow keys; a header click collapses it, and a double-click
// on a floating panel's header sends it home. Docked, it collapses into its
// edge, as it also does when resized well past its narrowest, and a button on
// that edge brings it back. Floating, it collapses to its header, which away
// from the pointer fades to Leika's mark, the connection status.

import { PanelLeftOpen, PanelRightOpen } from "lucide-react";
import React from "react";

import { motionExceedsThreshold } from "../dragUtils";
import { FLOATING_SURFACE } from "../components/ui/popup";
import { cn } from "../lib/utils";
import { bindPointerGesture, tryCapture, tryRelease } from "../pointerGesture";
import { ControlPanelContents, PanelHeader } from "./ControlPanel";
import {
  type ControlPanelLayout,
  FLOATING_INSET_PX,
  useControlPanel,
} from "./controlPanelLayout";
import { MAX_CONTROL_WIDTH_PX, MIN_CONTROL_WIDTH_PX } from "./controlWidth";
import { useSelectedPageHasGui } from "./GuiState";
import { RAISED_CONTROL_CLASS } from "./headerControl";
import { HeaderIconButton } from "./PanelPopouts";

type Edge = "left" | "right";
type PointerDown = React.PointerEvent<HTMLElement>;

/** A drag released this close to a canvas edge docks the panel there. */
const EDGE_ZONE_PX = 48;
const DOUBLE_CLICK_MS = 400;
/** A floating panel keeps this much of its header on the canvas. */
const KEEP_HEADER_PX = 40;
/** A resize always leaves this much of the canvas visible. */
const KEEP_CANVAS_PX = 100;
/** A brief slip off the collapsed header should not hide its controls. */
const AUTOHIDE_DELAY_MS = 1_000;
/** A docked panel resized below this width collapses into its edge, as a
 * sidebar does once dragged well past its narrowest. */
const COLLAPSE_BELOW_PX = MIN_CONTROL_WIDTH_PX / 2;
/** One arrow key's resize step; Shift takes four. */
const RESIZE_STEP_PX = 16;
/** The pointer this near a collapsed docked panel's edge shows the button
 * that brings it back. */
const REVEAL_ZONE_PX = 48;

const clamp = (value: number, low: number, high: number) =>
  Math.max(low, Math.min(high, value));

/** Whether a collapsed card has been away from the pointer long enough to
 * fade. Native events follow the physical card, so moving into a portaled
 * menu counts as leaving; moves and presses reveal a card dragged under the
 * pointer without an enter event. CSS keeps open popouts and keyboard focus
 * visible after the timer. */
function useIdle(
  card: React.RefObject<HTMLElement | null>,
  collapsed: boolean,
) {
  const [idle, setIdle] = React.useState(false);
  React.useEffect(() => {
    setIdle(false);
    const element = card.current;
    if (!collapsed || element === null) return;
    let timer: number | undefined;
    const reveal = () => {
      window.clearTimeout(timer);
      setIdle(false);
    };
    const leave = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => setIdle(true), AUTOHIDE_DELAY_MS);
    };
    const listening = new AbortController();
    const { signal } = listening;
    for (const type of ["pointerenter", "pointermove", "pointerdown"])
      element.addEventListener(type, reveal, { signal });
    element.addEventListener("pointerleave", leave, { signal });
    // A collapsed panel restored away from the pointer also hides.
    if (!element.matches(":hover")) leave();
    return () => {
      window.clearTimeout(timer);
      listening.abort();
    };
  }, [card, collapsed]);
  return idle;
}

export function ControlPanelFrame() {
  const panel = useControlPanel();
  const layout = panel.store();
  const hasGui = useSelectedPageHasGui();
  const cardRef = React.useRef<HTMLElement>(null);
  const docked = layout.placement !== "floating";
  // Collapsed, a docked panel is out of the window; a floating one keeps its
  // header, which fades while idle.
  const stowed = docked && layout.collapsed;
  const idle = useIdle(cardRef, layout.collapsed && !docked);
  // A keyboard toggle of a docked panel hands focus between the header and
  // the edge's button, so it is not lost with whichever one hides.
  const focusToggle = React.useRef(false);
  const foldRef = React.useRef<HTMLSpanElement>(null);
  React.useEffect(() => {
    if (!stowed && focusToggle.current) foldRef.current?.focus();
    focusToggle.current = false;
  }, [stowed]);
  const toggle = React.useCallback(
    (collapsed: boolean) => {
      focusToggle.current = panel.store.get().placement !== "floating";
      panel.save({ collapsed });
    },
    [panel],
  );
  // Kept while the panel moves or resizes, so the header skips those renders.
  const fold = React.useMemo(
    () => ({
      collapsed: layout.collapsed,
      onToggle: () => toggle(!layout.collapsed),
      ref: foldRef,
    }),
    [layout.collapsed, toggle],
  );
  const [dropEdge, setDropEdge] = React.useState<Edge | null>(null);
  const lastClick = React.useRef(Number.NEGATIVE_INFINITY);
  // A floating panel keeps its header on the canvas.
  const floatingTop = `clamp(0px, ${layout.top}px, calc(100% - ${KEEP_HEADER_PX}px))`;
  // The gesture in flight, cancelled if the panel unmounts under it.
  const gesture = React.useRef<(() => void) | null>(null);
  React.useEffect(() => () => gesture.current?.(), []);

  /** Follow one pointer until it lifts, from the geometry it started on.
   * Escape or a lost pointer restores the layout it started from. */
  const follow = (
    event: PointerDown,
    onMove: (move: PointerEvent, start: DOMRect, canvas: DOMRect) => void,
    onRelease: () => void,
  ) => {
    gesture.current?.();
    const { currentTarget: element, pointerId } = event;
    const before = panel.store.get();
    const card = cardRef.current!;
    const start = card.getBoundingClientRect();
    const canvas = card.parentElement!.getBoundingClientRect();
    // Captured so the gesture keeps its moves over pane iframes.
    tryCapture(element, pointerId);
    const end = (cancelled: boolean) => {
      detach();
      tryRelease(element, pointerId);
      gesture.current = null;
      setDropEdge(null);
      if (cancelled) panel.preview(before);
      else onRelease();
    };
    const detach = bindPointerGesture(
      (move) => onMove(move, start, canvas),
      (_event, cancelled) => end(cancelled),
      pointerId,
    );
    gesture.current = () => end(true);
  };

  const onHeaderPointerDown = (event: PointerDown) => {
    // Events from portaled popups bubble through React to the header, and a
    // press on one of its controls is the control's.
    const target = event.target as Element;
    if (
      event.button !== 0 ||
      !event.currentTarget.contains(target) ||
      target.closest("a, button")
    )
      return;
    // A handle: no text selection, and focus stays put.
    event.preventDefault();
    const pressed: [number, number] = [event.clientX, event.clientY];
    const { width, collapsed } = panel.store.get();
    let dragging = false;
    let edge: Edge | null = null;
    follow(
      event,
      ({ clientX, clientY, pointerType }, card, canvas) => {
        if (
          !dragging &&
          !motionExceedsThreshold(pressed, [clientX, clientY], pointerType)
        )
          return;
        dragging = true;
        edge =
          clientX - canvas.left < EDGE_ZONE_PX
            ? "left"
            : canvas.right - clientX < EDGE_ZONE_PX
              ? "right"
              : null;
        setDropEdge(edge);
        panel.preview({
          placement: "floating",
          right: clamp(
            canvas.right - card.right - (clientX - pressed[0]),
            0,
            canvas.width - width,
          ),
          top: clamp(
            card.top - canvas.top + (clientY - pressed[1]),
            0,
            canvas.height - KEEP_HEADER_PX,
          ),
        });
      },
      () => {
        const now = performance.now();
        // A docked panel's first click collapses it out of the window, so
        // its header takes no second.
        const doubleClick =
          !docked && !dragging && now - lastClick.current < DOUBLE_CLICK_MS;
        lastClick.current =
          dragging || doubleClick ? Number.NEGATIVE_INFINITY : now;
        if (dragging) panel.save(edge === null ? {} : { placement: edge });
        else if (doubleClick) panel.reset();
        else panel.save({ collapsed: !collapsed });
      },
    );
  };

  /** The layout that moves the `side` edge to give the panel `wanted`
   * width, as far as the canvas allows. */
  const resized = (
    side: Edge,
    wanted: number,
    card: DOMRect,
    canvas: DOMRect,
  ): Partial<ControlPanelLayout> => {
    const maxWidth = clamp(
      canvas.width - KEEP_CANVAS_PX,
      MIN_CONTROL_WIDTH_PX,
      MAX_CONTROL_WIDTH_PX,
    );
    const width = clamp(wanted, MIN_CONTROL_WIDTH_PX, maxWidth);
    // A floating panel is placed by its right edge.
    if (side === "right" && !docked) {
      const right = canvas.right - card.right - (width - card.width);
      return { width, right: Math.max(0, right) };
    }
    return docked ? { width, collapsed: false } : { width };
  };

  const onResizePointerDown = (side: Edge) => (event: PointerDown) => {
    if (event.button !== 0) return;
    event.preventDefault();
    const pressedX = event.clientX;
    const before = panel.store.get().width;
    follow(
      event,
      ({ clientX }, card, canvas) => {
        const delta = side === "left" ? pressedX - clientX : clientX - pressedX;
        // Docked, dragging well past the narrowest width collapses the panel,
        // keeping its width for its return; dragging back out restores it.
        if (docked && before + delta < COLLAPSE_BELOW_PX)
          return panel.preview({ width: before, collapsed: true });
        panel.preview(resized(side, before + delta, card, canvas));
      },
      () => panel.save(),
    );
  };

  const onResizeKeyDown =
    (side: Edge) => (event: React.KeyboardEvent<HTMLElement>) => {
      const direction =
        event.key === "ArrowLeft" ? -1 : event.key === "ArrowRight" ? 1 : 0;
      if (direction === 0 || gesture.current !== null) return;
      event.preventDefault();
      const step = RESIZE_STEP_PX * (event.shiftKey ? 4 : 1);
      const delta = (side === "left" ? -direction : direction) * step;
      const { width } = panel.store.get();
      // Docked, a step narrower than the narrowest collapses the panel into
      // its edge, and focus moves to the button that brings it back.
      if (docked && delta < 0 && width <= MIN_CONTROL_WIDTH_PX)
        return toggle(true);
      const card = cardRef.current!;
      panel.save(
        resized(
          side,
          width + delta,
          card.getBoundingClientRect(),
          card.parentElement!.getBoundingClientRect(),
        ),
      );
    };

  return (
    <>
      {dropEdge !== null && (
        // Where the panel docks if released here.
        <div
          aria-hidden="true"
          data-leika-dock-preview={dropEdge}
          className="pointer-events-none absolute inset-y-(--leika-pane-gap) z-5 rounded-(--leika-pane-radius) bg-foreground/5 ring-1 ring-(--leika-hairline) ring-inset motion-safe:animate-in motion-safe:fade-in-0 motion-safe:duration-150"
          style={{
            [dropEdge]: "var(--leika-pane-gap)",
            width: `calc(${layout.width}px - 2 * var(--leika-pane-gap))`,
          }}
        />
      )}
      {stowed && (
        <RevealButton
          edge={layout.placement as Edge}
          autoFocus={focusToggle.current}
          onClick={() => toggle(false)}
        />
      )}
      <aside
        ref={cardRef}
        aria-label="Controls"
        data-testid="control-panel"
        data-leika-placement={layout.placement}
        data-leika-collapsed={layout.collapsed || undefined}
        data-leika-idle={(layout.collapsed && idle) || undefined}
        // Hidden rather than unmounted, so half-typed values survive.
        hidden={stowed}
        className={cn(
          // The body row scrolls within the panel's height, and the column
          // shrinks below its contents so long labels truncate.
          "leika-control-panel absolute z-10 grid max-w-full grid-cols-1 grid-rows-[auto_minmax(0,1fr)] text-sm text-foreground",
          docked
            ? "panel-surface-background"
            : [FLOATING_SURFACE, "panel-surface-card"],
        )}
        style={
          docked
            ? {
                top: 0,
                bottom: 0,
                [layout.placement]: 0,
                width: layout.width,
              }
            : {
                // A shrinking window pulls a saved position into view.
                right: `clamp(0px, ${layout.right}px, calc(100% - ${layout.width}px))`,
                top: floatingTop,
                width: layout.width,
                // Its body scrolls within the window, under a whole header.
                maxHeight: `max(var(--leika-panel-header), calc(100% - ${floatingTop} - ${FLOATING_INSET_PX}px))`,
              }
        }
      >
        <div
          data-testid="control-panel-handle"
          className="flex h-(--leika-panel-header) cursor-grab touch-none items-center p-3 select-none active:cursor-grabbing"
          onPointerDown={onHeaderPointerDown}
        >
          <PanelHeader fold={fold} />
        </div>
        {/* Hidden rather than unmounted, so half-typed values survive a
            collapse. */}
        <div
          hidden={!hasGui || layout.collapsed}
          className="min-h-0 scroll-py-1.5 overflow-x-hidden overflow-y-auto overscroll-contain rounded-[inherit] px-3 pb-3"
          data-leika-panel-body
        >
          <ControlPanelContents />
        </div>
        {(["left", "right"] as const)
          .filter((side) => side !== layout.placement)
          .map((side) => (
            // Keyboard focus marks it in the ring color, as a pane divider. A
            // finger gets a wider strip.
            <div
              key={side}
              role="separator"
              tabIndex={0}
              aria-label="Resize controls"
              aria-orientation="vertical"
              aria-valuemin={MIN_CONTROL_WIDTH_PX}
              aria-valuemax={MAX_CONTROL_WIDTH_PX}
              aria-valuenow={layout.width}
              aria-keyshortcuts="ArrowLeft ArrowRight Shift+ArrowLeft Shift+ArrowRight"
              data-testid={`control-panel-resize-${side}`}
              className={cn(
                "group/resize absolute inset-y-0 z-10 flex w-2 cursor-ew-resize touch-none items-center justify-center outline-none pointer-coarse:w-6",
                side === "left"
                  ? "-left-1 pointer-coarse:-left-3"
                  : "-right-1 pointer-coarse:-right-3",
              )}
              onPointerDown={onResizePointerDown(side)}
              onKeyDown={onResizeKeyDown(side)}
            >
              <span
                aria-hidden="true"
                className="pointer-events-none h-8 max-h-full w-[3px] rounded-full bg-ring opacity-0 group-focus-visible/resize:opacity-100"
              />
            </div>
          ))}
      </aside>
    </>
  );
}

/** The way back to a panel collapsed into its docked edge: a round button
 * centered on that edge. It shows while the pointer is near the edge, has
 * keyboard focus, or the panel has just collapsed, and always on a screen
 * without hover. */
function RevealButton({
  edge,
  autoFocus,
  onClick,
}: {
  edge: Edge;
  autoFocus: boolean;
  onClick: () => void;
}) {
  const ref = React.useRef<HTMLButtonElement>(null);
  const [near, setNear] = React.useState(false);
  const [fresh, setFresh] = React.useState(true);
  React.useEffect(() => {
    const timer = window.setTimeout(() => setFresh(false), AUTOHIDE_DELAY_MS);
    const canvas = ref.current!.parentElement!;
    const onMove = ({ clientX }: PointerEvent) => {
      const bounds = canvas.getBoundingClientRect();
      const inset =
        edge === "left" ? clientX - bounds.left : bounds.right - clientX;
      setNear(inset >= 0 && inset < REVEAL_ZONE_PX);
    };
    // Leaving the window, or entering a pane's frame, ends the moves.
    const onOut = ({ relatedTarget }: PointerEvent) => {
      if (relatedTarget === null || relatedTarget instanceof HTMLIFrameElement)
        setNear(false);
    };
    const listening = new AbortController();
    const { signal } = listening;
    window.addEventListener("pointermove", onMove, { signal });
    window.addEventListener("pointerout", onOut, { signal });
    return () => {
      window.clearTimeout(timer);
      listening.abort();
    };
  }, [edge]);
  const Icon = edge === "left" ? PanelLeftOpen : PanelRightOpen;
  return (
    <HeaderIconButton
      ref={ref}
      data-leika-panel-reveal={edge}
      aria-label="Expand controls"
      hint="Expand controls"
      autoFocus={autoFocus}
      onClick={onClick}
      className={cn(
        RAISED_CONTROL_CLASS,
        // Centered by its margins: the button's press nudge owns `translate`.
        "absolute inset-y-0 z-10 my-auto transition-opacity duration-150",
        edge === "left" ? "left-2" : "right-2",
        near || fresh
          ? "opacity-100"
          : "opacity-0 focus-visible:opacity-100 [@media(hover:none)]:opacity-100",
      )}
    >
      <Icon />
    </HeaderIconButton>
  );
}
