// The desktop control panel, a Rex sidebar. Docked to the left or right edge
// it is painted on the window chrome, full height, and the canvas gives up its
// width; dragged out by its header it floats over the canvas as a window. A
// click on the header collapses it to the header and back; a double-click
// sends it home. Away from the pointer, a collapsed header fades to its status
// badge. Its side edges resize its width. Its header row is as tall as the
// page tabs beside it, which the Compact pane style shortens.

import React from "react";

import { motionExceedsThreshold } from "../dragUtils";
import { cn } from "../lib/utils";
import { bindPointerGesture, tryCapture, tryRelease } from "../pointerGesture";
import { useViewer } from "../ViewerContext";
import { ControlPanelContents, PanelHeader } from "./ControlPanel";
import {
  type ControlPanelLayout,
  FLOATING_INSET_PX,
  useControlPanel,
} from "./controlPanelLayout";
import { MAX_CONTROL_WIDTH_PX, MIN_CONTROL_WIDTH_PX } from "./controlWidth";
import { useSelectedPageGuiRoot } from "./pageGui";

type Edge = "left" | "right";

/** A drag released this close to a canvas edge docks the panel there. */
const EDGE_ZONE_PX = 48;
/** Two header clicks this close together are a double-click. */
const DOUBLE_CLICK_MS = 400;
/** A floating panel keeps this much of its header on the canvas. */
const KEEP_HEADER_PX = 40;
/** A resize always leaves this much of the canvas visible. */
const KEEP_CANVAS_PX = 100;
/** A brief slip off the collapsed header should not hide its controls. */
const AUTOHIDE_DELAY_MS = 1_000;

const clamp = (value: number, low: number, high: number) =>
  Math.max(low, Math.min(high, value));

export function ControlPanelFrame() {
  const panel = useControlPanel();
  const layout = panel.store();
  const viewer = useViewer();
  // Without any GUI on the selected page -- connecting, inactive, or a page
  // the server added no controls to -- the panel is its header alone.
  const root = useSelectedPageGuiRoot();
  const hasGenerated = viewer.useGui(
    (state) =>
      root !== null &&
      Object.keys(state.guiUuidSetFromContainerUuid[root] ?? {}).length > 0,
  );
  const cardRef = React.useRef<HTMLDivElement>(null);
  const [idle, setIdle] = React.useState(false);
  React.useEffect(() => {
    setIdle(false);
    const card = cardRef.current;
    if (!layout.collapsed || card === null) return;

    let timer: number | undefined;
    const reveal = () => {
      window.clearTimeout(timer);
      setIdle(false);
    };
    const leave = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => setIdle(true), AUTOHIDE_DELAY_MS);
    };
    // Native events follow the physical card, so moving into a portaled menu
    // counts as leaving. Movement and presses also reveal a card dragged
    // under the pointer without an enter event. CSS keeps open popouts and
    // keyboard-focused controls visible even once this timer has elapsed.
    const revealEvents = ["pointerenter", "pointermove", "pointerdown"];
    for (const type of revealEvents) card.addEventListener(type, reveal);
    card.addEventListener("pointerleave", leave);
    // A saved collapsed panel also hides when restored away from the pointer.
    if (!card.matches(":hover")) leave();
    return () => {
      window.clearTimeout(timer);
      for (const type of revealEvents) card.removeEventListener(type, reveal);
      card.removeEventListener("pointerleave", leave);
    };
  }, [layout.collapsed]);
  const [dropEdge, setDropEdge] = React.useState<Edge | null>(null);
  const lastClick = React.useRef(Number.NEGATIVE_INFINITY);
  // The gesture in flight, cancelled if the panel unmounts under it.
  const gesture = React.useRef<(() => void) | null>(null);
  React.useEffect(() => () => gesture.current?.(), []);

  const compact = viewer.useSettings((state) => state.paneStyle === "compact");
  const hasPageTabs = viewer.useViewport((state) => state.pageOrder.length > 1);
  const docked = layout.placement !== "floating";
  // Collapsed in its docked corner, the header stays on the chrome when it
  // has the page tabs' row to sit in; with no tabs it is over the panes.
  const raised = !docked || (layout.collapsed && !hasPageTabs);
  const showBody = hasGenerated && !layout.collapsed;

  /** Follow one pointer until it lifts. Escape, or losing the pointer, puts
   * back the layout the gesture started from. */
  const follow = (
    event: React.PointerEvent<HTMLElement>,
    onMove: (move: PointerEvent) => void,
    onRelease: () => void,
  ) => {
    gesture.current?.();
    const element = event.currentTarget;
    const before = panel.store.get();
    // Captured so the gesture keeps its moves over pane iframes.
    tryCapture(element, event.pointerId);
    const end = (cancelled: boolean) => {
      detach();
      tryRelease(element, event.pointerId);
      gesture.current = null;
      setDropEdge(null);
      if (cancelled) panel.preview(before);
      else onRelease();
    };
    const detach = bindPointerGesture(
      onMove,
      (_event, cancelled) => end(cancelled),
      event.pointerId,
    );
    gesture.current = () => end(true);
  };

  const canvasRect = () =>
    cardRef.current!.parentElement!.getBoundingClientRect();

  const onHeaderPointerDown = (event: React.PointerEvent<HTMLElement>) => {
    if (event.button !== 0) return;
    // React portals bubble through the header, but their popups and backdrops
    // are outside its drag/collapse surface.
    if (!event.currentTarget.contains(event.target as Node)) return;
    // The header is a handle: no text selection, and focus stays put.
    event.preventDefault();
    const start: [number, number] = [event.clientX, event.clientY];
    const before = panel.store.get();
    const canvas = canvasRect();
    const card = cardRef.current!.getBoundingClientRect();
    // Floating offsets that keep the header under the pointer, wherever the
    // panel starts.
    const startRight = canvas.right - card.right;
    const startTop = card.top - canvas.top;
    let dragging = false;
    let edge: Edge | null = null;
    follow(
      event,
      (move) => {
        const point: [number, number] = [move.clientX, move.clientY];
        if (!dragging && !motionExceedsThreshold(start, point)) return;
        dragging = true;
        edge =
          point[0] - canvas.left < EDGE_ZONE_PX
            ? "left"
            : canvas.right - point[0] < EDGE_ZONE_PX
              ? "right"
              : null;
        setDropEdge(edge);
        panel.preview({
          placement: "floating",
          right: clamp(
            startRight - (point[0] - start[0]),
            0,
            canvas.width - before.width,
          ),
          top: clamp(
            startTop + (point[1] - start[1]),
            0,
            canvas.height - KEEP_HEADER_PX,
          ),
        });
      },
      () => {
        if (dragging) {
          lastClick.current = Number.NEGATIVE_INFINITY;
          panel.save(edge === null ? {} : { placement: edge });
          return;
        }
        const now = performance.now();
        if (now - lastClick.current < DOUBLE_CLICK_MS) {
          lastClick.current = Number.NEGATIVE_INFINITY;
          panel.reset();
        } else {
          lastClick.current = now;
          panel.save({ collapsed: !before.collapsed });
        }
      },
    );
  };

  const onResizePointerDown =
    (side: Edge) => (event: React.PointerEvent<HTMLElement>) => {
      if (event.button !== 0) return;
      event.preventDefault();
      const startX = event.clientX;
      const before = panel.store.get();
      const canvas = canvasRect();
      const card = cardRef.current!.getBoundingClientRect();
      const maxWidth = clamp(
        canvas.width - KEEP_CANVAS_PX,
        MIN_CONTROL_WIDTH_PX,
        MAX_CONTROL_WIDTH_PX,
      );
      follow(
        event,
        (move) => {
          const delta = move.clientX - startX;
          const width = clamp(
            before.width + (side === "left" ? -delta : delta),
            MIN_CONTROL_WIDTH_PX,
            maxWidth,
          );
          const change: Partial<ControlPanelLayout> = { width };
          // A floating panel is placed by its right edge, which only a
          // right-side resize moves.
          if (side === "right" && !docked) {
            change.right = Math.max(
              0,
              canvas.right - card.right - (width - card.width),
            );
          }
          panel.preview(change);
        },
        () => panel.save(),
      );
    };

  return (
    <>
      {dropEdge !== null && (
        // Where the panel will dock if released here: a slot the size of the
        // docked panel, set in from the window's edges like the pane cards.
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
      <div
        ref={cardRef}
        data-testid="control-panel"
        data-leika-placement={layout.placement}
        data-leika-collapsed={layout.collapsed || undefined}
        data-leika-idle={(layout.collapsed && idle) || undefined}
        className={cn(
          // A grid: the body row then scrolls inside whatever height the
          // panel is given or capped at. The column must also shrink below
          // its contents' natural width so long labels truncate within it.
          "leika-control-panel absolute z-10 grid max-w-full grid-cols-1 grid-rows-[auto_minmax(0,1fr)] text-sm text-foreground",
          // Docked, the panel is part of the window chrome, and the pane
          // cards' own edges are what set it apart. Floating, or folded to
          // its header over the panes, it is a window raised off them, and
          // whatever inside it has to hide what is behind it paints the card.
          raised
            ? "rounded-xl bg-card shadow-(--leika-shadow-floating) [--leika-panel-surface:var(--card)]"
            : "bg-background",
        )}
        style={
          docked
            ? {
                top: 0,
                bottom: layout.collapsed ? undefined : 0,
                [layout.placement]: 0,
                width: layout.width,
              }
            : {
                // A shrinking window pulls a saved position back into view.
                right: `clamp(0px, ${layout.right}px, calc(100% - ${layout.width}px))`,
                top: `clamp(0px, ${layout.top}px, calc(100% - ${KEEP_HEADER_PX}px))`,
                width: layout.width,
                maxHeight: `calc(100% - ${2 * FLOATING_INSET_PX}px)`,
              }
        }
      >
        <div
          data-testid="control-panel-handle"
          className={cn(
            "flex cursor-grab touch-none items-center px-3 select-none active:cursor-grabbing",
            compact ? "h-8" : "h-10",
          )}
          onPointerDown={onHeaderPointerDown}
        >
          <PanelHeader />
        </div>
        {/* Hidden rather than unmounted, so half-typed values survive a
            collapse. The top padding gives first-row ink that rises above
            its box room inside the scroll clip, and the clip keeps to a
            floating window's rounded corners. */}
        <div
          hidden={!showBody}
          className="min-h-0 overflow-y-auto rounded-[inherit] px-3 pt-1 pb-3"
          data-leika-panel-body
        >
          <ControlPanelContents />
        </div>
        {(["left", "right"] as const)
          .filter((side) => side !== layout.placement)
          .map((side) => (
            <div
              key={side}
              data-testid={`control-panel-resize-${side}`}
              className={cn(
                "absolute inset-y-0 z-10 w-2 cursor-ew-resize touch-none",
                side === "left" ? "-left-1" : "-right-1",
              )}
              onPointerDown={onResizePointerDown(side)}
            />
          ))}
      </div>
    </>
  );
}
