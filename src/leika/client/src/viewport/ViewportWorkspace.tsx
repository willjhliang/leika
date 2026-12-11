import React from "react";
import { LayoutGrid } from "lucide-react";
import { useViewer } from "../ViewerContext";
import { hotkeyMatches } from "../commandHotkeys";
import { motionExceedsThreshold } from "../dragUtils";
import { isFormElement } from "../utils/isFormElement";
import { bindPointerGesture, tryCapture, tryRelease } from "../pointerGesture";
import { prefersReducedMotion } from "../utils/motion";
import {
  type Divider,
  type DropRegion,
  type Edge,
  type Geometry,
  type GridRect,
  type GridSpec,
  type Layout,
  type Size,
  EMPTY_LAYOUT,
  WORKSPACE_PADDING,
  cardStyle,
  dropPane,
  dropTarget,
  gridFor,
  layoutGeometry,
  paneToward,
  resizeAt,
  sameLayout,
} from "./layout";
import {
  displayedViewportPage,
  isViewportPageReady,
  zoomedViewportPaneId,
} from "./ViewportState";
import { PaneKindIcon, ViewportPaneHost } from "./ViewportPaneHost";
import { ViewportDivider } from "./ViewportDivider";

const MODIFIER_KEYS = new Set(["Alt", "Control", "Meta", "Shift"]);
const ARROW_EDGES: Partial<Record<string, Edge>> = {
  ArrowLeft: "left",
  ArrowRight: "right",
  ArrowUp: "top",
  ArrowDown: "bottom",
};

/** Compact panes are one surface: no gap between them and no rounding. */
const COMPACT_PANE_TOKENS = {
  "--leika-pane-gap": "0px",
  "--leika-pane-radius": "0px",
} as React.CSSProperties;

interface GestureStart {
  pointerId: number;
  grip: HTMLElement;
  /** Remove the gesture's window listeners. */
  detach: () => void;
  startLayout: Layout;
  startEpoch: number;
  /** Locked for the gesture: a drop preview never rescales the workspace. */
  grid: GridSpec;
  size: Size;
}

/** Where a dragged pane would land: the layout a drop makes, and its card. */
interface DropHint {
  paneId: string;
  region: DropRegion;
  layout: Layout;
  rect: GridRect;
  grid: GridSpec;
}

type GestureFields =
  | {
      kind: "pane";
      paneId: string;
      geometry: Geometry;
      start: [number, number];
      /** The pointer has moved far enough for the press to be a drag. */
      dragging: boolean;
      hint: DropHint | null;
    }
  | {
      kind: "divider";
      divider: Divider;
      /** Where on the divider it was grabbed, in grid cells. */
      offset: number;
      layout: Layout;
      gridLine: number;
    };

type Gesture = GestureStart & GestureFields;

/** The workspace root's content box, which the pane grid divides: whole-pixel
 * client size less padding, so cells land on whole pixels. The size keeps its
 * identity until it changes. */
function useWorkspaceSize(root: React.RefObject<HTMLDivElement | null>): Size {
  const [size, setSize] = React.useState<Size>({ width: 0, height: 0 });
  React.useLayoutEffect(() => {
    const element = root.current!;
    const update = () => {
      const style = getComputedStyle(element);
      const padding = (a: string, b: string) =>
        parseFloat(style.getPropertyValue(a)) +
        parseFloat(style.getPropertyValue(b));
      const width =
        element.clientWidth - padding("padding-left", "padding-right");
      const height =
        element.clientHeight - padding("padding-top", "padding-bottom");
      setSize((current) =>
        current.width === width && current.height === height
          ? current
          : { width, height },
      );
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(element);
    return () => observer.disconnect();
  }, [root]);
  return size;
}

/** A client point in grid cells, or null before the canvas has a size. */
function gridPoint(
  canvas: HTMLElement | null,
  grid: GridSpec,
  { clientX, clientY }: { clientX: number; clientY: number },
) {
  if (canvas === null || grid.cellWidth <= 0 || grid.cellHeight <= 0)
    return null;
  const bounds = canvas.getBoundingClientRect();
  return {
    x: (clientX - bounds.left) / grid.cellWidth,
    y: (clientY - bounds.top) / grid.cellHeight,
  };
}

const geometryTransition = (ms: number) =>
  ["left", "top", "width", "height"]
    .map((property) => `${property} ${ms}ms ease-out`)
    .join(", ");

/** The axis a divider's grid line counts along, as announced. */
const lineAxis = (divider: Divider) =>
  divider.direction === "row" ? "column" : "row";

/** The drag indicator beside the pointer, kept on screen: it is at most
 * 16rem wide (`max-w-64`) and 2rem tall (`h-8`). */
const indicatorPosition = ({ clientX, clientY }: PointerPosition) => ({
  left: `clamp(8px, ${clientX + 12}px, calc(100vw - 16rem - 8px))`,
  top: `clamp(8px, ${clientY + 12}px, calc(100vh - 2rem - 8px))`,
});
type PointerPosition = { clientX: number; clientY: number };

/** The pane a zoom hotkey means: after keyboard input, the one whose header
 * has focus; after pointer input, the one under the pointer. Either falls
 * back to the other. */
function zoomHotkeyTarget(root: HTMLElement, keyboardLast: boolean) {
  const focused = document.activeElement?.closest<HTMLElement>(
    "[data-viewport-pane-header]",
  );
  const focusedPane =
    (focused && root.contains(focused) && focused.dataset.viewportPaneHeader) ||
    null;
  const hoveredPane =
    root.querySelector<HTMLElement>("[data-viewport-pane]:hover")?.dataset
      .viewportPane ?? null;
  return keyboardLast
    ? (focusedPane ?? hoveredPane)
    : (hoveredPane ?? focusedPane);
}

/** The pane workspace: the displayed page's panes tiled on a grid, with
 * dividers to resize them, header drags to rearrange them, and zoom. */
export function ViewportWorkspace() {
  const viewer = useViewer();
  const { viewportActions: actions, useViewport } = viewer;
  const pageId = useViewport((s) => displayedViewportPage(s)?.pageId ?? null);
  const layout = useViewport(
    (s) => displayedViewportPage(s)?.layout ?? EMPTY_LAYOUT,
  );
  // Visibility changes layout, not renderer ownership: a hidden pane keeps
  // its renderer, so an iframe does not reconnect and a video keeps its time
  // and manual pause.
  const paneIds = useViewport(
    (s) => Object.keys(displayedViewportPage(s)?.panes ?? {}),
    (a, b) => a.length === b.length && a.every((id, index) => id === b[index]),
  );
  const interactive = useViewport(isViewportPageReady);
  const epoch = useViewport((s) => s.interactionEpoch);
  // Rearranging and resizing are off while a pane is zoomed: the tiled
  // geometry they act on is not on screen.
  const zoomedPaneId = useViewport(zoomedViewportPaneId);
  const rearrangeable = interactive && zoomedPaneId === null;
  const paneStyle = viewer.useSettings((s) => s.paneStyle);
  const compact = paneStyle === "compact";
  const rootRef = React.useRef<HTMLDivElement>(null);
  const canvasRef = React.useRef<HTMLDivElement>(null);
  const size = useWorkspaceSize(rootRef);
  const gestureRef = React.useRef<Gesture | null>(null);
  // A copy of the gesture for rendering, taken whenever what it shows changes.
  const [view, setView] = React.useState<Gesture | null>(null);
  const indicatorRef = React.useRef<HTMLDivElement>(null);
  const pointerRef = React.useRef<PointerPosition>({ clientX: 0, clientY: 0 });
  const [announcement, setAnnouncement] = React.useState("");
  const motion = !prefersReducedMotion();
  const paneTransition = motion
    ? geometryTransition(view?.kind === "divider" ? 80 : 160)
    : undefined;

  const displayLayout = view?.kind === "divider" ? view.layout : layout;
  // A gesture's locked grid fits only the layout it started from. A
  // server-driven layout change can land one render before the effect that
  // cancels the gesture; a fresh grid keeps that render within the new
  // layout's minimum spans.
  const grid =
    view !== null &&
    (view.kind === "divider" || sameLayout(view.startLayout, layout))
      ? view.grid
      : gridFor(displayLayout, size);
  const geometry = React.useMemo(
    () => layoutGeometry(displayLayout.root, grid.columns, grid.rows),
    [displayLayout.root, grid.columns, grid.rows],
  );

  const pane = (paneId: string) =>
    displayedViewportPage(useViewport.get())?.panes[paneId];
  const title = (paneId: string) =>
    pane(paneId)?.props.title ?? "viewport pane";

  const commit = (next: Layout, current: Layout, message: string) => {
    if (sameLayout(next, current)) return;
    actions.commitUserLayout(next);
    setAnnouncement(message);
  };

  const clearGesture = React.useCallback(() => {
    const gesture = gestureRef.current;
    gestureRef.current = null;
    setView(null);
    if (gesture === null) return;
    gesture.detach();
    tryRelease(gesture.grip, gesture.pointerId);
  }, []);

  // A topology change or workspace resize invalidates in-flight paths and
  // geometry. Cancel instead of committing stale state.
  React.useEffect(() => {
    const gesture = gestureRef.current;
    if (
      gesture !== null &&
      (!interactive ||
        !sameLayout(gesture.startLayout, layout) ||
        gesture.startEpoch !== epoch ||
        gesture.size !== size)
    )
      clearGesture();
  }, [clearGesture, epoch, layout, interactive, size]);

  React.useEffect(() => clearGesture, [clearGesture]);

  const moveGesture = (event: PointerPosition) => {
    const gesture = gestureRef.current;
    if (gesture === null) return;
    const point = gridPoint(canvasRef.current, gesture.grid, event);
    if (gesture.kind === "divider") {
      if (point === null) return;
      const along = gesture.divider.direction === "row" ? point.x : point.y;
      const line = Math.round(along - gesture.offset);
      const resized = resizeAt(gesture.startLayout, gesture.divider, line);
      if (resized.gridLine === gesture.gridLine) return;
      Object.assign(gesture, resized);
      setView({ ...gesture });
      return;
    }
    if (!gesture.dragging) {
      if (
        !motionExceedsThreshold(gesture.start, [event.clientX, event.clientY])
      )
        return;
      gesture.dragging = true;
      setView({ ...gesture });
    }
    pointerRef.current = { clientX: event.clientX, clientY: event.clientY };
    if (indicatorRef.current !== null)
      Object.assign(indicatorRef.current.style, indicatorPosition(event));
    if (point === null) return;
    const target = dropTarget(
      gesture.geometry.panes,
      gesture.paneId,
      point.x,
      point.y,
    );
    let hint: DropHint | null = null;
    if (target !== null) {
      const { paneId, region } = target;
      if (gesture.hint?.paneId === paneId && gesture.hint.region === region)
        return;
      const next = dropPane(
        gesture.startLayout,
        gesture.paneId,
        paneId,
        region,
      );
      const grid = gridFor(next, gesture.size);
      const card = layoutGeometry(next.root, grid.columns, grid.rows).panes[
        gesture.paneId
      ];
      if (card !== undefined)
        hint = { ...target, layout: next, rect: card, grid };
    }
    if (hint === gesture.hint) return;
    gesture.hint = hint;
    setView({ ...gesture });
  };

  const endGesture = (event: PointerEvent, cancelled: boolean) => {
    const gesture = gestureRef.current;
    if (gesture === null) return;
    if (!cancelled) moveGesture(event);
    clearGesture();
    // A press that never became a drag is a click.
    if (gesture.kind === "pane" && !gesture.dragging) return;
    if (cancelled) return setAnnouncement("Viewport gesture cancelled.");
    // The page or layout the gesture started from may be gone.
    const state = useViewport.get();
    if (
      state.interactionEpoch !== gesture.startEpoch ||
      !isViewportPageReady(state) ||
      !sameLayout(state.pages[state.activePageId!].layout, gesture.startLayout)
    )
      return;
    if (gesture.kind === "divider") {
      const { divider, gridLine } = gesture;
      const message = `Moved viewport divider to ${lineAxis(divider)} ${gridLine}.`;
      commit(gesture.layout, gesture.startLayout, message);
    } else if (gesture.hint !== null) {
      const { paneId, region, layout: next } = gesture.hint;
      const [source, target] = [title(gesture.paneId), title(paneId)];
      commit(
        next,
        gesture.startLayout,
        region === "center"
          ? `Swapped ${source} with ${target}.`
          : `Moved ${source} ${region} of ${target}.`,
      );
    }
  };

  /** Start a gesture from a press on a header or divider, unless one may not
   * start now. */
  const beginGesture = (
    event: React.PointerEvent<HTMLElement>,
    fields: GestureFields,
  ) => {
    if (
      !rearrangeable ||
      event.button !== 0 ||
      gestureRef.current !== null ||
      grid.cellWidth <= 0 ||
      grid.cellHeight <= 0
    )
      return;
    event.stopPropagation();
    // A header press keeps its default: the browser gives the handle pointer
    // focus, which shows no ring, and `select-none` stops text selection.
    if (fields.kind === "divider") event.preventDefault();
    // Captured so the gesture keeps its moves over pane iframes.
    tryCapture(event.currentTarget, event.pointerId);
    const gesture = {
      ...fields,
      pointerId: event.pointerId,
      grip: event.currentTarget,
      detach: bindPointerGesture(moveGesture, endGesture, event.pointerId),
      startLayout: layout,
      startEpoch: epoch,
      grid,
      size,
    } as Gesture;
    gestureRef.current = gesture;
    setView({ ...gesture });
  };

  const beginDividerDrag = (
    event: React.PointerEvent<HTMLElement>,
    divider: Divider,
  ) => {
    const point = gridPoint(canvasRef.current, grid, event);
    if (point === null) return;
    const along = divider.direction === "row" ? point.x : point.y;
    beginGesture(event, {
      kind: "divider",
      divider,
      offset: along - divider.coordinate,
      layout,
      gridLine: divider.coordinate,
    });
  };

  const resizeWithKeyboard = (
    event: React.KeyboardEvent<HTMLElement>,
    divider: Divider,
  ) => {
    if (!rearrangeable || gestureRef.current !== null) return;
    const vertical = divider.direction === "row";
    const step =
      event.key === (vertical ? "ArrowLeft" : "ArrowUp")
        ? -1
        : event.key === (vertical ? "ArrowRight" : "ArrowDown")
          ? 1
          : 0;
    if (step === 0) return;
    event.preventDefault();
    event.stopPropagation();
    const line = divider.coordinate + step * (event.shiftKey ? 4 : 1);
    const resized = resizeAt(layout, divider, line);
    const panes = `${title(divider.beforePaneId)} and ${title(divider.afterPaneId)}`;
    commit(
      resized.layout,
      layout,
      `Resized ${panes} at ${lineAxis(divider)} ${resized.gridLine}.`,
    );
  };

  const swapWithKeyboard = (
    event: React.KeyboardEvent<HTMLElement>,
    paneId: string,
  ) => {
    const edge = ARROW_EDGES[event.key];
    if (
      !rearrangeable ||
      !event.shiftKey ||
      edge === undefined ||
      gestureRef.current !== null
    )
      return;
    const targetId = paneToward(geometry.panes, paneId, edge);
    if (targetId === null) return;
    event.preventDefault();
    event.stopPropagation();
    commit(
      dropPane(layout, paneId, targetId, "center"),
      layout,
      `Swapped ${title(paneId)} with ${title(targetId)}.`,
    );
  };

  const toggleZoom = (paneId: string) => {
    const zoomed = zoomedViewportPaneId(useViewport.get());
    actions.setZoomedPane(zoomed === paneId ? null : paneId);
  };

  // Mod+E zooms a pane and restores it, and Escape restores it. Like the
  // command palette's hotkeys they listen on the window, and they skip keys
  // typed into fields or already handled by a popup, menu or dialog.
  React.useEffect(() => {
    // Whether the latest navigation input was the keyboard rather than the
    // pointer. Modifiers and the hotkeys themselves do not count.
    let keyboardLast = false;
    const onPointer = () => {
      keyboardLast = false;
    };
    const onKeyDown = (event: KeyboardEvent) => {
      const zoomKey = hotkeyMatches(event, "mod+e");
      if (!zoomKey && !hotkeyMatches(event, "escape")) {
        if (!MODIFIER_KEYS.has(event.key)) keyboardLast = true;
        return;
      }
      const root = rootRef.current;
      if (
        root === null ||
        event.defaultPrevented ||
        isFormElement(event.target)
      )
        return;
      // A held key toggles once, not on every repeat.
      if (event.repeat) return event.preventDefault();
      // Either key restores a zoom; only Mod+E zooms.
      const zoomed = zoomedViewportPaneId(viewer.useViewport.get()) !== null;
      const target =
        zoomed || !zoomKey ? null : zoomHotkeyTarget(root, keyboardLast);
      if (!zoomed && target === null) return;
      event.preventDefault();
      viewer.viewportActions.setZoomedPane(target);
    };
    const listening = new AbortController();
    const { signal } = listening;
    for (const type of ["pointermove", "pointerdown"])
      window.addEventListener(type, onPointer, { passive: true, signal });
    window.addEventListener("keydown", onKeyDown, { signal });
    return () => listening.abort();
  }, [viewer]);

  const hint = view?.kind === "pane" ? view.hint : null;
  const dragged = view?.kind === "pane" && view.dragging ? view.paneId : null;
  const draggedPane = dragged === null ? undefined : pane(dragged);
  return (
    <div
      ref={rootRef}
      data-viewport-workspace
      data-viewport-pane-style={paneStyle}
      aria-busy={!interactive}
      className="relative isolate size-full overflow-hidden bg-background"
      style={{
        padding: WORKSPACE_PADDING,
        ...(compact && COMPACT_PANE_TOKENS),
      }}
    >
      <div
        ref={canvasRef}
        data-viewport-grid-canvas
        inert={!interactive}
        className="relative min-h-full min-w-full overflow-hidden"
        style={{
          width: grid.columns * grid.cellWidth,
          height: grid.rows * grid.cellHeight,
          // Compact panes share one card surface; comfortable ones sit on
          // the chrome.
          background:
            compact && displayLayout.root !== null ? "var(--card)" : undefined,
        }}
      >
        {paneIds.map((paneId) => (
          <ViewportPaneHost
            key={`${pageId ?? "none"}:${paneId}`}
            pageId={pageId}
            paneId={paneId}
            // The zoomed pane takes the whole grid; the rest keep their
            // slots, hidden.
            rect={
              paneId === zoomedPaneId
                ? { x: 0, y: 0, width: grid.columns, height: grid.rows }
                : (geometry.panes[paneId] ?? null)
            }
            grid={grid}
            zoom={
              zoomedPaneId === null
                ? "none"
                : zoomedPaneId === paneId
                  ? "zoomed"
                  : "hidden"
            }
            geometryTransition={paneTransition}
            isDragging={dragged === paneId}
            onHeaderPointerDown={(event, paneId) =>
              beginGesture(event, {
                kind: "pane",
                paneId,
                geometry,
                start: [event.clientX, event.clientY],
                dragging: false,
                hint: null,
              })
            }
            onHeaderKeyDown={swapWithKeyboard}
            onToggleZoom={toggleZoom}
          />
        ))}

        {zoomedPaneId === null &&
          geometry.dividers.map((divider) => (
            <ViewportDivider
              key={divider.key}
              divider={divider}
              grid={grid}
              compact={compact}
              active={
                view?.kind === "divider" && view.divider.key === divider.key
              }
              geometryTransition={paneTransition}
              label={`Resize ${title(divider.beforePaneId)} and ${title(divider.afterPaneId)} panes`}
              onPointerDown={(event) => beginDividerDrag(event, divider)}
              onKeyDown={(event) => resizeWithKeyboard(event, divider)}
            />
          ))}

        {hint !== null && (
          // Shaped like the card the dragged pane would become.
          <div
            data-viewport-drop-hint={
              hint.region === "center" ? "swap" : "split"
            }
            className="pointer-events-none z-50 rounded-(--leika-pane-radius) bg-primary/10 inset-ring-1 inset-ring-primary/30"
            style={{
              ...cardStyle(hint.rect, hint.grid),
              transition: motion ? geometryTransition(120) : undefined,
            }}
          />
        )}

        {interactive && displayLayout.root === null && (
          <div
            data-viewport-empty
            className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center gap-2 text-sm text-muted-foreground"
          >
            <LayoutGrid aria-hidden="true" className="size-5 opacity-60" />
            No panes on this page
          </div>
        )}
      </div>

      {dragged !== null && (
        <div
          ref={indicatorRef}
          data-viewport-drag-indicator
          data-viewport-pane-id={dragged}
          aria-hidden="true"
          className="pointer-events-none fixed z-1000 flex h-8 w-max max-w-64 items-center gap-1.5 rounded-lg bg-card px-2.5 text-sm font-medium text-foreground shadow-(--leika-shadow-floating)"
          style={{
            ...indicatorPosition(pointerRef.current),
            cursor: "grabbing",
          }}
        >
          <PaneKindIcon kind={draggedPane?.kind ?? "empty"} />
          <span className="truncate">{title(dragged)}</span>
        </div>
      )}

      <div aria-live="polite" aria-atomic="true" className="sr-only">
        {announcement}
      </div>
    </div>
  );
}
