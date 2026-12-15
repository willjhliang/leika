import React from "react";
import { createPortal, flushSync } from "react-dom";
import { GripVertical, LayoutGrid } from "lucide-react";
import { useViewer } from "../ViewerContext";
import { hotkeyMatches } from "../commandHotkeys";
import { motionExceedsThreshold } from "../dragUtils";
import { cn } from "../lib/utils";
import { isFormElement } from "../utils/isFormElement";
import { shallowArrayEqual } from "../utils/shallowArrayEqual";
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
  dividerShares,
  dropPane,
  dropTarget,
  gridFor,
  layoutGeometry,
  paneToward,
  resizeAt,
  sameLayout,
} from "./layout";
import {
  paneNames,
  paneTitle,
  samePaneNames,
  zoomedViewportPaneId,
} from "./ViewportState";
import { ViewportPageContext, useFrozenView } from "./ViewportPageContext";
import { type PaneTitleHandlers, ViewportPaneHost } from "./ViewportPaneHost";
import { type DividerHandlers, ViewportDivider } from "./ViewportDivider";

const MODIFIER_KEYS = new Set(["Alt", "Control", "Meta", "Shift"]);
const ARROW_EDGES: Partial<Record<string, Edge>> = {
  ArrowLeft: "left",
  ArrowRight: "right",
  ArrowUp: "top",
  ArrowDown: "bottom",
};
/** How a pane dropped on another's edge sits relative to it. */
const RELATIONS: Record<Edge, string> = {
  top: "above",
  bottom: "below",
  left: "left of",
  right: "right of",
};

interface GestureStart {
  pointerId: number;
  pointerType: string;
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
      /** What the handle shows, which the drag preview repeats: the pane's
       * title, or a grip when it has none. */
      title: string | null;
      geometry: Geometry;
      start: [number, number];
      /** The handle's box at the press, which the drag preview takes. */
      handle: DOMRect;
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
 * identity until it changes. A change renders in the frame the workspace
 * resized, so the panes land with the workspace instead of trailing it. */
function useWorkspaceSize(root: React.RefObject<HTMLDivElement | null>): Size {
  const [size, setSize] = React.useState<Size>({ width: 0, height: 0 });
  React.useLayoutEffect(() => {
    const element = root.current!;
    let current = { width: 0, height: 0 };
    const update = () => {
      const style = getComputedStyle(element);
      const padding = (a: string, b: string) =>
        parseFloat(style.getPropertyValue(a)) +
        parseFloat(style.getPropertyValue(b));
      const width =
        element.clientWidth - padding("padding-left", "padding-right");
      const height =
        element.clientHeight - padding("padding-top", "padding-bottom");
      if (width === current.width && height === current.height) return;
      current = { width, height };
      setSize(current);
    };
    update();
    const observer = new ResizeObserver(() => flushSync(update));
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
    .map((property) => `${property} ${ms}ms var(--ease-out)`)
    .join(", ");

/** `handlers` as the same object on every render, whose functions call the
 * latest render's, so a memoized child given them skips renders that change
 * nothing it shows. */
function useStableHandlers<T extends object>(handlers: T): T {
  const latest = React.useRef(handlers);
  React.useLayoutEffect(() => {
    latest.current = handlers;
  });
  const [stable] = React.useState(
    () =>
      Object.fromEntries(
        Object.keys(handlers).map((key) => [
          key,
          (...args: unknown[]) =>
            (Reflect.get(latest.current, key) as (...a: unknown[]) => void)(
              ...args,
            ),
        ]),
      ) as T,
  );
  return stable;
}

/** The pane a zoom hotkey means: after keyboard input, the one whose title
 * row has focus; after pointer input, the one under the pointer. Either
 * falls back to the other. */
function zoomHotkeyTarget(canvas: HTMLElement, keyboardLast: boolean) {
  const focused = document.activeElement?.closest<HTMLElement>(
    "[data-viewport-pane-title]",
  );
  const focusedPane =
    (focused &&
      canvas.contains(focused) &&
      focused.dataset.viewportPaneTitle) ||
    null;
  const hoveredPane =
    canvas.querySelector<HTMLElement>("[data-viewport-pane]:hover")?.dataset
      .viewportPane ?? null;
  return keyboardLast
    ? (focusedPane ?? hoveredPane)
    : (hoveredPane ?? focusedPane);
}

/** The pane workspace: a canvas for every page, so a page switch keeps
 * every pane mounted as it was, of which only the active page's shows. */
export function ViewportWorkspace() {
  const { useViewport } = useViewer();
  const pageOrder = useViewport((s) => s.pageOrder);
  const activePageId = useViewport((s) => s.activePageId);
  const replay = useViewport((s) => s.replay);
  const rootRef = React.useRef<HTMLDivElement>(null);
  // Set for the next render when it moves panes in answer to the keyboard:
  // those land at once, as a workspace resize does. Pointer rearranges,
  // pointer zoom and server layouts ease.
  const snapRef = React.useRef(false);
  const size = useWorkspaceSize(rootRef);
  const [announcement, setAnnouncement] = React.useState("");
  const handleDescription = React.useId();
  return (
    <div
      ref={rootRef}
      data-viewport-workspace
      aria-busy={replay !== "complete"}
      className="relative isolate size-full overflow-hidden bg-background"
      style={{ padding: WORKSPACE_PADDING }}
    >
      {/* A first load shows no page until the replay is complete. */}
      {replay !== "loading" &&
        pageOrder.map((pageId) => (
          <ViewportPage
            key={pageId}
            pageId={pageId}
            active={pageId === activePageId}
            size={size}
            snapRef={snapRef}
            announce={setAnnouncement}
            handleDescription={handleDescription}
          />
        ))}
      <p id={handleDescription} hidden>
        Drag onto another pane to swap with it, or onto its edge to split it.
        Shift and an arrow key swap with the neighboring pane.
      </p>
      <div aria-live="polite" aria-atomic="true" className="sr-only">
        {announcement}
      </div>
    </div>
  );
}

/** One page's panes tiled on a grid that fills the workspace. The active
 * page's take dividers to resize them, title drags to rearrange them, and
 * zoom; any other page is laid out the same, out of sight, inert and frozen:
 * its panes keep their size and do not render until it shows. A hidden page
 * keeps the workspace size it was laid out at, and takes a new one when it
 * shows, so a resize renders only the page in sight; one never laid out at a
 * real size takes the first, so its panes have their size before it shows. */
const ViewportPage = React.memo(ViewportPageCanvas, (previous, next) =>
  (Object.keys(next) as (keyof typeof next)[]).every(
    (key) =>
      Object.is(previous[key], next[key]) ||
      (key === "size" &&
        !next.active &&
        previous.size.width > 0 &&
        previous.size.height > 0),
  ),
);

function ViewportPageCanvas({
  pageId,
  active,
  size,
  snapRef,
  announce,
  handleDescription,
}: {
  pageId: string;
  active: boolean;
  size: Size;
  snapRef: React.RefObject<boolean>;
  announce: (message: string) => void;
  /** The ID of the drag handles' instructions. */
  handleDescription: string;
}) {
  const viewer = useViewer();
  const { viewportActions: actions } = viewer;
  const replay = viewer.useViewport((s) => s.replay);
  // A reconnect's replay renders once it is complete, so the replay's
  // intermediate states never show. A hidden page takes its latest then, and
  // whenever it gains or loses a pane, so each pane loads when created.
  const livePaneIds = viewer.useViewport(
    (s) => Object.keys(s.pages[pageId]?.panes ?? {}),
    shallowArrayEqual,
  );
  const useViewport = useFrozenView(
    viewer.useViewport,
    !active || replay !== "complete",
    replay === "complete" ? livePaneIds : replay,
  );
  const scope = React.useMemo(
    () => ({ pageId, active, useViewport }),
    [pageId, active, useViewport],
  );
  const layout = useViewport((s) => s.pages[pageId]?.layout ?? EMPTY_LAYOUT);
  // Visibility changes layout, not renderer ownership: a hidden pane keeps
  // its renderer, so an iframe does not reconnect and a video keeps its time
  // and manual pause.
  const paneIds = useViewport(
    (s) => Object.keys(s.pages[pageId]?.panes ?? {}),
    shallowArrayEqual,
  );
  const names = useViewport((s) => paneNames(s.pages[pageId]), samePaneNames);
  const interactive = active && replay === "complete";
  const epoch = useViewport((s) => s.interactionEpoch);
  // Rearranging and resizing are off while a pane is zoomed: the tiled
  // geometry they act on is not on screen.
  const zoomedPaneId = useViewport((s) => zoomedViewportPaneId(s, pageId));
  const rearrangeable = interactive && zoomedPaneId === null;
  const compact = viewer.useSettings((s) => s.style === "compact");
  const canvasRef = React.useRef<HTMLDivElement>(null);
  const gestureRef = React.useRef<Gesture | null>(null);
  // A copy of the gesture for rendering, taken whenever what it shows changes.
  const [view, setView] = React.useState<Gesture | null>(null);
  const indicatorRef = React.useRef<HTMLDivElement>(null);
  // How far a pane gesture's pointer is from its press, as a CSS `translate`.
  const carryRef = React.useRef("0px 0px");
  // The size this page was last laid out at: panes land at once on a new
  // one, whether the workspace resized in sight or while the page was hidden.
  const laidOutAt = React.useRef(size);
  const motion =
    !prefersReducedMotion() && !snapRef.current && laidOutAt.current === size;
  React.useLayoutEffect(() => {
    snapRef.current = false;
    laidOutAt.current = size;
  });
  const paneTransition = motion
    ? geometryTransition(view?.kind === "divider" ? 80 : 160)
    : undefined;

  const displayLayout = view?.kind === "divider" ? view.layout : layout;
  // A gesture's locked grid fits only the layout it started from. A
  // server-driven layout change can land one render before the effect that
  // cancels the gesture; a fresh grid keeps that render within the new
  // layout's minimum spans.
  const fittedGrid = React.useMemo(
    () => gridFor(displayLayout, size),
    [displayLayout, size],
  );
  const grid =
    view !== null &&
    (view.kind === "divider" || sameLayout(view.startLayout, layout))
      ? view.grid
      : fittedGrid;
  const geometry = React.useMemo(
    () => layoutGeometry(displayLayout.root, grid.columns, grid.rows),
    [displayLayout.root, grid.columns, grid.rows],
  );

  const name = (paneId: string) => names[paneId] ?? "Pane";

  /** What moving `divider` to grid line `line` announces. */
  const resizeMessage = (divider: Divider, line: number) => {
    const [before, after] = dividerShares(divider, line);
    return `Resized ${name(divider.beforePaneId)} to ${before}% and ${name(divider.afterPaneId)} to ${after}%.`;
  };

  /** Commit and announce a layout the viewer made; one made with the keyboard
   * lands at once. */
  const commit = (
    next: Layout,
    current: Layout,
    message: string,
    keyboard = false,
  ) => {
    if (sameLayout(next, current)) return;
    if (keyboard) snapRef.current = true;
    actions.commitUserLayout(next);
    announce(message);
  };

  const clearGesture = React.useCallback(() => {
    const gesture = gestureRef.current;
    gestureRef.current = null;
    setView(null);
    if (gesture === null) return;
    gesture.detach();
    tryRelease(gesture.grip, gesture.pointerId);
    // A handle carried short of a drag goes back; after a drag it is hidden
    // until this clears.
    if (gesture.kind === "pane") gesture.grip.style.translate = "";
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

  const moveGesture = (event: PointerEvent) => {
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
    // The pointer carries the handle from its first move, and the drag
    // preview that takes its place, by the point where it grabbed it.
    const end: [number, number] = [event.clientX, event.clientY];
    carryRef.current = `${end[0] - gesture.start[0]}px ${end[1] - gesture.start[1]}px`;
    (indicatorRef.current ?? gesture.grip).style.translate = carryRef.current;
    if (!gesture.dragging) {
      if (!motionExceedsThreshold(gesture.start, end, gesture.pointerType))
        return;
      gesture.dragging = true;
      setView({ ...gesture });
    }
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
    if (cancelled) return announce("Drag cancelled.");
    // The page or layout the gesture started from may be gone.
    const state = viewer.useViewport.get();
    if (
      state.interactionEpoch !== gesture.startEpoch ||
      state.replay !== "complete" ||
      state.activePageId !== pageId ||
      !sameLayout(state.pages[pageId].layout, gesture.startLayout)
    )
      return;
    if (gesture.kind === "divider") {
      const { divider, gridLine } = gesture;
      commit(
        gesture.layout,
        gesture.startLayout,
        resizeMessage(divider, gridLine),
      );
    } else if (gesture.hint !== null) {
      const { paneId, region, layout: next } = gesture.hint;
      const [source, target] = [name(gesture.paneId), name(paneId)];
      commit(
        next,
        gesture.startLayout,
        region === "center"
          ? `Swapped ${source} with ${target}.`
          : `Moved ${source} ${RELATIONS[region]} ${target}.`,
      );
    }
  };

  /** Start a gesture from a press on a pane's drag handle or a divider,
   * unless one may not start now. */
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
    // A handle press keeps its default: the browser gives the handle pointer
    // focus, which shows no ring, and `select-none` stops text selection.
    if (fields.kind === "divider") event.preventDefault();
    // Captured so the gesture keeps its moves over pane iframes.
    tryCapture(event.currentTarget, event.pointerId);
    const gesture = {
      ...fields,
      pointerId: event.pointerId,
      pointerType: event.pointerType,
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
    divider: Divider,
    event: React.PointerEvent<HTMLElement>,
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
    divider: Divider,
    event: React.KeyboardEvent<HTMLElement>,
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
    commit(
      resized.layout,
      layout,
      resizeMessage(divider, resized.gridLine),
      true,
    );
  };

  const swapWithKeyboard = (
    paneId: string,
    event: React.KeyboardEvent<HTMLElement>,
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
      `Swapped ${name(paneId)} with ${name(targetId)}.`,
      true,
    );
  };

  /** Zoom a pane, or restore it if zoomed; from the keyboard, at once. */
  const toggleZoom = (paneId: string, keyboard: boolean) => {
    const zoomed = zoomedViewportPaneId(viewer.useViewport.get());
    if (keyboard) snapRef.current = true;
    actions.setZoomedPane(zoomed === paneId ? null : paneId);
  };

  // The same functions on every render, calling this render's, so that a
  // render that leaves a pane's or divider's place alone skips it.
  const titleHandlers = useStableHandlers<PaneTitleHandlers>({
    pointerDown: (paneId, event) =>
      beginGesture(event, {
        kind: "pane",
        paneId,
        title: paneTitle(viewer.useViewport.get().pages[pageId].panes[paneId]),
        geometry,
        start: [event.clientX, event.clientY],
        handle: event.currentTarget.getBoundingClientRect(),
        dragging: false,
        hint: null,
      }),
    keyDown: swapWithKeyboard,
    // A click with no pointer presses (detail 0) is the keyboard's.
    toggleZoom: (paneId, event) => toggleZoom(paneId, event.detail === 0),
  });
  const dividerHandlers = useStableHandlers<DividerHandlers>({
    pointerDown: beginDividerDrag,
    keyDown: resizeWithKeyboard,
  });

  // Mod+E zooms a pane and restores it, and Escape restores it, at once. Like
  // the command palette's hotkeys they listen on the window, and they skip
  // keys typed into fields or already handled by a popup, menu or dialog.
  React.useEffect(() => {
    if (!active) return;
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
      const canvas = canvasRef.current;
      if (
        canvas === null ||
        event.defaultPrevented ||
        isFormElement(event.target)
      )
        return;
      // A held key toggles once, not on every repeat.
      if (event.repeat) return event.preventDefault();
      // Either key restores a zoom; only Mod+E zooms.
      const zoomed = zoomedViewportPaneId(viewer.useViewport.get()) !== null;
      const target =
        zoomed || !zoomKey ? null : zoomHotkeyTarget(canvas, keyboardLast);
      if (!zoomed && target === null) return;
      event.preventDefault();
      snapRef.current = true;
      viewer.viewportActions.setZoomedPane(target);
    };
    const listening = new AbortController();
    const { signal } = listening;
    for (const type of ["pointermove", "pointerdown"])
      window.addEventListener(type, onPointer, { passive: true, signal });
    window.addEventListener("keydown", onKeyDown, { signal });
    return () => listening.abort();
  }, [viewer, active, snapRef]);

  const hint = view?.kind === "pane" ? view.hint : null;
  const drag = view?.kind === "pane" && view.dragging ? view : null;
  return (
    <ViewportPageContext value={scope}>
      <div
        ref={canvasRef}
        data-viewport-grid-canvas
        data-viewport-page={pageId}
        inert={!interactive}
        aria-hidden={!active || undefined}
        className="absolute overflow-hidden"
        style={{
          // Over the workspace's content box, which every page fills.
          left: WORKSPACE_PADDING,
          top: WORKSPACE_PADDING,
          minWidth: size.width,
          minHeight: size.height,
          width: grid.columns * grid.cellWidth,
          height: grid.rows * grid.cellHeight,
          visibility: active ? undefined : "hidden",
          // Skips the hidden page's rendering, which a frame in it inherits:
          // Chromium then runs no animation frames there, so a Viser scene
          // draws nothing until shown. Layout reads still answer.
          contentVisibility: active ? undefined : "hidden",
          // Compact panes share one card surface; comfortable ones sit on
          // the chrome.
          background:
            compact && displayLayout.root !== null ? "var(--card)" : undefined,
        }}
      >
        {paneIds.map((paneId) => (
          <ViewportPaneHost
            key={paneId}
            paneId={paneId}
            name={name(paneId)}
            handleDescription={handleDescription}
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
            isDragging={drag?.paneId === paneId}
            handlers={titleHandlers}
          />
        ))}

        {active &&
          zoomedPaneId === null &&
          geometry.dividers.map((divider) => {
            const [before, after] = dividerShares(divider);
            const [first, second] = [
              name(divider.beforePaneId),
              name(divider.afterPaneId),
            ];
            return (
              <ViewportDivider
                key={divider.key}
                divider={divider}
                grid={grid}
                compact={compact}
                geometryTransition={paneTransition}
                label={`Resize ${first} and ${second}`}
                valueText={`${first} ${before}%, ${second} ${after}%`}
                handlers={dividerHandlers}
              />
            );
          })}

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

      {drag !== null &&
        // The handle lifted off its pane: in its box, carried as far as the
        // pointer has moved, and on the body, so it shows over the control
        // panel too.
        createPortal(
          <div
            ref={indicatorRef}
            data-viewport-drag-indicator
            aria-hidden="true"
            className={cn(
              "pointer-events-none fixed z-1000 flex items-center rounded-full bg-card text-sm text-foreground shadow-(--leika-shadow-floating)",
              drag.title === null ? "justify-center corner-round" : "px-2.5",
            )}
            style={{
              left: drag.handle.left,
              top: drag.handle.top,
              width: drag.handle.width,
              height: drag.handle.height,
              translate: carryRef.current,
              cursor: "grabbing",
            }}
          >
            {drag.title === null ? (
              <GripVertical className="size-[calc(var(--leika-header-control)*0.57)]" />
            ) : (
              <span dir="auto" className="truncate">
                {drag.title}
              </span>
            )}
          </div>,
          document.body,
        )}
    </ViewportPageContext>
  );
}
