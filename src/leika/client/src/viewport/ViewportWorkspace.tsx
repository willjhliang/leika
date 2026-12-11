import React from "react";
import { LayoutGrid } from "lucide-react";
import { useViewer } from "../ViewerContext";
import { hotkeyMatches } from "../commandHotkeys";
import { motionExceedsThreshold } from "../dragUtils";
import { isFormElement } from "../utils/isFormElement";
import { bindPointerGesture, tryCapture, tryRelease } from "../pointerGesture";
import { prefersReducedMotion } from "../utils/motion";
import {
  type ViewportDropRegion,
  type ViewportLayout,
  dropViewportPane,
  sameViewportLayout,
} from "./layoutModel";
import {
  type DividerGeometry,
  type GridRect,
  type GridSpec,
  type LayoutGeometry,
  type WorkspaceSize,
  computeLayoutGeometry,
  directionalPaneTarget,
  dropRegionForPoint,
  gridSpecForLayout,
  pointInsidePane,
  resizeLayoutAtGridLine,
} from "./gridLayout";
import {
  displayedViewportPage,
  initialViewportLayout,
  isViewportPageReady,
  zoomedViewportPaneId,
  type ViewportPane,
} from "./ViewportState";
import { WORKSPACE_PADDING, panePositionStyle } from "./workspaceGeometry";
import { PaneKindIcon, ViewportPaneHost } from "./ViewportPaneHost";
import { ViewportDivider } from "./ViewportDivider";

const EMPTY_VIEWPORT_LAYOUT = initialViewportLayout();

const MODIFIER_KEYS = new Set(["Alt", "Control", "Meta", "Shift"]);

/** Compact panes are one surface: no gap between them and no rounding. */
const COMPACT_PANE_TOKENS = {
  "--leika-pane-gap": "0px",
  "--leika-pane-radius": "0px",
} as React.CSSProperties;

const ARROW_DIRECTIONS: Partial<
  Record<string, "left" | "right" | "top" | "bottom">
> = {
  ArrowLeft: "left",
  ArrowRight: "right",
  ArrowUp: "top",
  ArrowDown: "bottom",
};

/** Where a dragged pane would land: the layout a drop there makes, and the
 * pane's rectangle in it. */
interface DropHint {
  targetPaneId: string;
  region: ViewportDropRegion;
  layout: ViewportLayout;
  rect: GridRect;
  grid: GridSpec;
}

interface GestureBase {
  pointerId: number;
  grip: HTMLElement;
  /** Remove the gesture's window listeners. */
  detach: () => void;
  startLayout: ViewportLayout;
  startInteractionEpoch: number;
  grid: GridSpec;
  workspaceSize: WorkspaceSize;
}

interface PaneGesture extends GestureBase {
  kind: "pane";
  sourcePaneId: string;
  startGeometry: LayoutGeometry;
  start: [number, number];
  /** The pointer has moved far enough for the press to be a drag. */
  dragStarted: boolean;
  hint: DropHint | null;
}

interface DividerGesture extends GestureBase {
  kind: "divider";
  divider: DividerGeometry;
  /** Where on the divider it was grabbed, in grid cells. */
  pointerOffset: number;
  layout: ViewportLayout;
  gridLine: number;
}

type WorkspaceGesture = PaneGesture | DividerGesture;

/** The workspace root's content box, which the pane grid divides. Unlike
 * `useElementSize`, this measures whole-pixel `clientWidth`/`clientHeight`
 * (scrollbars excluded) less padding, so cells land on whole pixels. The
 * size keeps its identity until it changes. */
function useWorkspaceSize(
  rootRef: React.RefObject<HTMLDivElement | null>,
): WorkspaceSize {
  const [size, setSize] = React.useState<WorkspaceSize>({
    width: 0,
    height: 0,
  });

  React.useLayoutEffect(() => {
    const root = rootRef.current;
    if (root === null) return;
    const update = () => {
      const style = getComputedStyle(root);
      const width =
        root.clientWidth -
        parseFloat(style.paddingLeft) -
        parseFloat(style.paddingRight);
      const height =
        root.clientHeight -
        parseFloat(style.paddingTop) -
        parseFloat(style.paddingBottom);
      setSize((current) =>
        current.width === width && current.height === height
          ? current
          : { width, height },
      );
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(root);
    return () => observer.disconnect();
  }, [rootRef]);

  return size;
}

/** A client point in grid cells of `grid`, or null before the canvas has a
 * size. */
function gridPoint(
  canvas: HTMLElement | null,
  grid: GridSpec,
  clientX: number,
  clientY: number,
): { x: number; y: number } | null {
  if (canvas === null || grid.cellWidth <= 0 || grid.cellHeight <= 0)
    return null;
  const bounds = canvas.getBoundingClientRect();
  return {
    x: (clientX - bounds.left) / grid.cellWidth,
    y: (clientY - bounds.top) / grid.cellHeight,
  };
}

function dropHint(
  gesture: PaneGesture,
  targetPaneId: string,
  region: ViewportDropRegion,
): DropHint | null {
  const layout = dropViewportPane(
    gesture.startLayout,
    gesture.sourcePaneId,
    targetPaneId,
    region,
  );
  const grid = gridSpecForLayout(layout, gesture.workspaceSize);
  const rect = computeLayoutGeometry(layout.root, grid.columns, grid.rows)
    .panes[gesture.sourcePaneId];
  return rect === undefined
    ? null
    : { targetPaneId, region, layout, rect, grid };
}

function geometryTransition(durationMs: number): string {
  return ["left", "top", "width", "height"]
    .map((property) => `${property} ${durationMs}ms ease-out`)
    .join(", ");
}

// The indicator is at most 16rem wide (`max-w-64`) and 2rem tall (`h-8`).
function dragIndicatorLeft(clientX: number): string {
  return `clamp(8px, ${clientX + 12}px, calc(100vw - 16rem - 8px))`;
}

function dragIndicatorTop(clientY: number): string {
  return `clamp(8px, ${clientY + 12}px, calc(100vh - 2rem - 8px))`;
}

/** The pane a zoom hotkey means: after keyboard input, the one whose header
 * has focus; after pointer input, the one under the pointer. Either falls
 * back to the other. */
function zoomHotkeyTarget(
  root: HTMLElement,
  keyboardLast: boolean,
): string | null {
  const focused = document.activeElement?.closest<HTMLElement>(
    "[data-viewport-pane-header]",
  );
  const focusedPane =
    focused && root.contains(focused)
      ? (focused.dataset.viewportPaneHeader ?? null)
      : null;
  const hovered = root.querySelector<HTMLElement>("[data-viewport-pane]:hover");
  const hoveredPane = hovered?.dataset.viewportPane ?? null;
  return keyboardLast
    ? (focusedPane ?? hoveredPane)
    : (hoveredPane ?? focusedPane);
}

/** The pane workspace: the displayed page's panes tiled on a grid, with
 * dividers to resize them, header drags to rearrange them, and zoom. */
export function ViewportWorkspace() {
  const viewer = useViewer();
  const actions = viewer.viewportActions;
  const displayPageId = viewer.useViewport((state) => state.displayPageId);
  const layout = viewer.useViewport(
    (state) => displayedViewportPage(state)?.layout ?? EMPTY_VIEWPORT_LAYOUT,
  );
  const interactive = viewer.useViewport(isViewportPageReady);
  const interactionEpoch = viewer.useViewport(
    (state) => state.interactionEpoch,
  );
  // Rearranging and resizing are off while a pane is zoomed: the tiled
  // geometry they act on is not on screen.
  const zoomedPaneId = viewer.useViewport(zoomedViewportPaneId);
  const rearrangeable = interactive && zoomedPaneId === null;
  const paneStyle = viewer.useSettings((state) => state.paneStyle);
  const compact = paneStyle === "compact";
  const rootRef = React.useRef<HTMLDivElement>(null);
  const canvasRef = React.useRef<HTMLDivElement>(null);
  const workspaceSize = useWorkspaceSize(rootRef);
  const gestureRef = React.useRef<WorkspaceGesture | null>(null);
  const dragIndicatorRef = React.useRef<HTMLDivElement>(null);
  const dragIndicatorPositionRef = React.useRef({ clientX: 0, clientY: 0 });
  const [draftLayout, setDraftLayout] = React.useState<ViewportLayout | null>(
    null,
  );
  const [shownDropHint, setShownDropHint] = React.useState<DropHint | null>(
    null,
  );
  const [gestureView, setGestureView] = React.useState<{
    kind: WorkspaceGesture["kind"];
    grid: GridSpec;
    startLayout: ViewportLayout;
    dividerKey?: string;
  } | null>(null);
  const [dragIndicator, setDragIndicator] = React.useState<{
    paneId: string;
    title: string;
    kind: ViewportPane["kind"];
  } | null>(null);
  const [announcement, setAnnouncement] = React.useState("");
  const motionEnabled = !prefersReducedMotion();
  const paneGeometryTransition = motionEnabled
    ? geometryTransition(gestureView?.kind === "divider" ? 80 : 160)
    : undefined;

  const displayLayout = draftLayout ?? layout;
  // A gesture's locked grid fits only the layout it started from. A
  // server-driven layout change can land one render before the effect that
  // cancels the gesture; a fresh grid keeps that render within the new
  // layout's minimum spans.
  const grid =
    gestureView !== null &&
    (draftLayout !== null ||
      sameViewportLayout(gestureView.startLayout, layout))
      ? gestureView.grid
      : gridSpecForLayout(displayLayout, workspaceSize);
  const geometry = React.useMemo(
    () => computeLayoutGeometry(displayLayout.root, grid.columns, grid.rows),
    [displayLayout.root, grid.columns, grid.rows],
  );

  const displayedPane = (paneId: string): ViewportPane | undefined =>
    displayedViewportPage(viewer.useViewport.get())?.panes[paneId];
  const paneTitle = (paneId: string): string =>
    displayedPane(paneId)?.props.title ?? "viewport pane";

  const commitLayout = (
    next: ViewportLayout,
    current: ViewportLayout,
    message: string,
  ): void => {
    if (sameViewportLayout(next, current)) return;
    actions.commitUserLayout(next);
    setAnnouncement(message);
  };

  /** Whether the page or layout a gesture started from is gone. */
  const isGestureStale = (gesture: GestureBase): boolean => {
    const state = viewer.useViewport.get();
    return (
      state.interactionEpoch !== gesture.startInteractionEpoch ||
      !isViewportPageReady(state) ||
      !sameViewportLayout(
        state.pages[state.activePageId!].layout,
        gesture.startLayout,
      )
    );
  };

  const positionDragIndicator = (clientX: number, clientY: number) => {
    dragIndicatorPositionRef.current = { clientX, clientY };
    const indicator = dragIndicatorRef.current;
    if (indicator === null) return;
    indicator.style.left = dragIndicatorLeft(clientX);
    indicator.style.top = dragIndicatorTop(clientY);
  };

  const applyPaneDragPoint = (
    gesture: PaneGesture,
    clientX: number,
    clientY: number,
  ) => {
    if (!interactive) return;
    if (!gesture.dragStarted) {
      if (!motionExceedsThreshold(gesture.start, [clientX, clientY])) return;
      gesture.dragStarted = true;
      setDragIndicator({
        paneId: gesture.sourcePaneId,
        title: paneTitle(gesture.sourcePaneId),
        kind: displayedPane(gesture.sourcePaneId)?.kind ?? "empty",
      });
    }
    positionDragIndicator(clientX, clientY);
    const point = gridPoint(canvasRef.current, gesture.grid, clientX, clientY);
    if (point === null) return;
    const target = Object.entries(gesture.startGeometry.panes).find(
      ([paneId, rect]) =>
        paneId !== gesture.sourcePaneId &&
        pointInsidePane(rect, point.x, point.y),
    );
    let hint: DropHint | null = null;
    if (target !== undefined) {
      const [targetPaneId, rect] = target;
      const region = dropRegionForPoint(rect, point.x, point.y);
      if (
        gesture.hint?.targetPaneId === targetPaneId &&
        gesture.hint.region === region
      )
        return;
      hint = dropHint(gesture, targetPaneId, region);
    }
    gesture.hint = hint;
    setShownDropHint(hint);
  };

  const applyDividerPoint = (
    gesture: DividerGesture,
    clientX: number,
    clientY: number,
  ) => {
    if (!interactive) return;
    const point = gridPoint(canvasRef.current, gesture.grid, clientX, clientY);
    if (point === null) return;
    const along = gesture.divider.direction === "row" ? point.x : point.y;
    const resized = resizeLayoutAtGridLine(
      gesture.startLayout,
      gesture.divider,
      Math.round(along - gesture.pointerOffset),
    );
    gesture.layout = resized.layout;
    gesture.gridLine = resized.gridLine;
    setDraftLayout(resized.layout);
  };

  const clearGesture = React.useCallback(() => {
    const gesture = gestureRef.current;
    gestureRef.current = null;
    setDraftLayout(null);
    setShownDropHint(null);
    setGestureView(null);
    setDragIndicator(null);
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
        !sameViewportLayout(gesture.startLayout, layout) ||
        gesture.startInteractionEpoch !== interactionEpoch ||
        gesture.workspaceSize !== workspaceSize)
    ) {
      clearGesture();
    }
  }, [clearGesture, interactionEpoch, layout, interactive, workspaceSize]);

  React.useEffect(() => clearGesture, [clearGesture]);

  const moveGesture = (event: PointerEvent) => {
    const gesture = gestureRef.current;
    if (gesture?.kind === "pane")
      applyPaneDragPoint(gesture, event.clientX, event.clientY);
    else if (gesture?.kind === "divider")
      applyDividerPoint(gesture, event.clientX, event.clientY);
  };

  const endGesture = (event: PointerEvent, cancelled: boolean) => {
    const gesture = gestureRef.current;
    if (gesture === null) return;
    if (!cancelled) moveGesture(event);
    clearGesture();
    // A press that never became a drag is a click.
    if (gesture.kind === "pane" && !gesture.dragStarted) return;
    if (cancelled) {
      setAnnouncement("Viewport gesture cancelled.");
      return;
    }
    if (isGestureStale(gesture)) return;
    if (gesture.kind === "divider") {
      const axis = gesture.divider.direction === "row" ? "column" : "row";
      commitLayout(
        gesture.layout,
        gesture.startLayout,
        `Moved viewport divider to ${axis} ${gesture.gridLine}.`,
      );
      return;
    }
    const hint = gesture.hint;
    if (hint === null) return;
    const source = paneTitle(gesture.sourcePaneId);
    const target = paneTitle(hint.targetPaneId);
    commitLayout(
      hint.layout,
      gesture.startLayout,
      hint.region === "center"
        ? `Swapped ${source} with ${target}.`
        : `Moved ${source} ${hint.region} of ${target}.`,
    );
  };

  /** Start a gesture from a press on a header or divider, unless one may not
   * start now. */
  const beginGesture = (
    event: React.PointerEvent<HTMLElement>,
  ): GestureBase | null => {
    if (
      !rearrangeable ||
      event.button !== 0 ||
      gestureRef.current !== null ||
      grid.cellWidth <= 0 ||
      grid.cellHeight <= 0
    )
      return null;
    event.stopPropagation();
    // Captured so the gesture keeps its moves over pane iframes.
    tryCapture(event.currentTarget, event.pointerId);
    return {
      pointerId: event.pointerId,
      grip: event.currentTarget,
      detach: bindPointerGesture(moveGesture, endGesture, event.pointerId),
      startLayout: layout,
      startInteractionEpoch: interactionEpoch,
      // Locked for the gesture: a drop preview never rescales the workspace.
      grid,
      workspaceSize,
    };
  };

  const beginPaneDrag = (
    event: React.PointerEvent<HTMLElement>,
    paneId: string,
  ) => {
    // The default stays: the browser focuses the handle as pointer focus,
    // which shows no focus ring, and the header's `select-none` keeps the
    // drag from selecting text.
    const base = beginGesture(event);
    if (base === null) return;
    gestureRef.current = {
      ...base,
      kind: "pane",
      sourcePaneId: paneId,
      startGeometry: computeLayoutGeometry(
        layout.root,
        grid.columns,
        grid.rows,
      ),
      start: [event.clientX, event.clientY],
      dragStarted: false,
      hint: null,
    };
    setGestureView({ kind: "pane", grid, startLayout: layout });
  };

  const beginDividerResize = (
    event: React.PointerEvent<HTMLElement>,
    divider: DividerGeometry,
  ) => {
    const point = gridPoint(
      canvasRef.current,
      grid,
      event.clientX,
      event.clientY,
    );
    if (point === null) return;
    const base = beginGesture(event);
    if (base === null) return;
    event.preventDefault();
    gestureRef.current = {
      ...base,
      kind: "divider",
      divider,
      pointerOffset:
        (divider.direction === "row" ? point.x : point.y) - divider.coordinate,
      layout,
      gridLine: divider.coordinate,
    };
    setGestureView({
      kind: "divider",
      grid,
      startLayout: layout,
      dividerKey: divider.key,
    });
  };

  const resizeDividerWithKeyboard = (
    event: React.KeyboardEvent<HTMLElement>,
    divider: DividerGeometry,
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
    const resized = resizeLayoutAtGridLine(
      layout,
      divider,
      divider.coordinate + step * (event.shiftKey ? 4 : 1),
    );
    const before = paneTitle(divider.beforePaneId);
    const after = paneTitle(divider.afterPaneId);
    const axis = vertical ? "column" : "row";
    commitLayout(
      resized.layout,
      layout,
      `Resized ${before} and ${after} at ${axis} ${resized.gridLine}.`,
    );
  };

  const swapPaneWithKeyboard = (
    event: React.KeyboardEvent<HTMLElement>,
    paneId: string,
  ) => {
    const direction = ARROW_DIRECTIONS[event.key];
    if (
      !rearrangeable ||
      !event.shiftKey ||
      direction === undefined ||
      gestureRef.current !== null
    )
      return;
    const targetPaneId = directionalPaneTarget(
      geometry.panes,
      paneId,
      direction,
    );
    if (targetPaneId === null) return;
    event.preventDefault();
    event.stopPropagation();
    commitLayout(
      dropViewportPane(layout, paneId, targetPaneId, "center"),
      layout,
      `Swapped ${paneTitle(paneId)} with ${paneTitle(targetPaneId)}.`,
    );
  };

  const toggleZoom = (paneId: string) => {
    const zoomed = zoomedViewportPaneId(viewer.useViewport.get());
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
      const escape = hotkeyMatches(event, "escape");
      const zoomKey = hotkeyMatches(event, "mod+e");
      if (!escape && !zoomKey) {
        if (!MODIFIER_KEYS.has(event.key)) keyboardLast = true;
        return;
      }
      const root = rootRef.current;
      if (root === null || event.defaultPrevented) return;
      if (isFormElement(event.target)) return;
      // A held key toggles once, not on every repeat.
      if (event.repeat) {
        event.preventDefault();
        return;
      }
      const zoomed = zoomedViewportPaneId(viewer.useViewport.get());
      if (zoomed !== null) {
        event.preventDefault();
        viewer.viewportActions.setZoomedPane(null);
      } else if (zoomKey) {
        const paneId = zoomHotkeyTarget(root, keyboardLast);
        if (paneId === null) return;
        event.preventDefault();
        viewer.viewportActions.setZoomedPane(paneId);
      }
    };
    window.addEventListener("pointermove", onPointer, { passive: true });
    window.addEventListener("pointerdown", onPointer, { passive: true });
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("pointermove", onPointer);
      window.removeEventListener("pointerdown", onPointer);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [viewer]);

  // Visibility changes layout, not renderer ownership: a hidden pane keeps
  // its renderer, so an iframe does not reconnect and a video keeps its time
  // and manual pause.
  const retainedPaneIds = viewer.useViewport(
    (state) => Object.keys(displayedViewportPage(state)?.panes ?? {}),
    (a, b) => a.length === b.length && a.every((id, index) => id === b[index]),
  );

  return (
    <div
      ref={rootRef}
      data-viewport-workspace
      data-viewport-pane-style={paneStyle}
      aria-busy={!interactive}
      style={{
        position: "relative",
        isolation: "isolate",
        width: "100%",
        height: "100%",
        overflow: "hidden",
        background: "var(--background)",
        padding: WORKSPACE_PADDING,
        ...(compact && COMPACT_PANE_TOKENS),
      }}
    >
      <div
        ref={canvasRef}
        data-viewport-grid-canvas
        inert={!interactive}
        style={{
          position: "relative",
          width: grid.columns * grid.cellWidth,
          height: grid.rows * grid.cellHeight,
          minWidth: "100%",
          minHeight: "100%",
          overflow: "hidden",
          // Compact panes share one card surface; comfortable ones sit on
          // the chrome.
          background:
            compact && displayLayout.root !== null ? "var(--card)" : undefined,
        }}
      >
        {retainedPaneIds.map((paneId) => (
          <ViewportPaneHost
            key={`${displayPageId ?? "none"}:${paneId}`}
            pageId={displayPageId}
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
            geometryTransition={paneGeometryTransition}
            isDragging={dragIndicator?.paneId === paneId}
            onHeaderPointerDown={beginPaneDrag}
            onHeaderKeyDown={swapPaneWithKeyboard}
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
              active={gestureView?.dividerKey === divider.key}
              geometryTransition={paneGeometryTransition}
              beforeTitle={paneTitle(divider.beforePaneId)}
              afterTitle={paneTitle(divider.afterPaneId)}
              onPointerDown={beginDividerResize}
              onKeyDown={resizeDividerWithKeyboard}
            />
          ))}

        {shownDropHint !== null && (
          // Shaped like the card the dragged pane would become.
          <div
            data-viewport-drop-hint={
              shownDropHint.region === "center" ? "swap" : "split"
            }
            className="pointer-events-none z-50 rounded-(--leika-pane-radius) bg-primary/10 inset-ring-1 inset-ring-primary/30"
            style={{
              ...panePositionStyle(shownDropHint.rect, shownDropHint.grid),
              transition: motionEnabled ? geometryTransition(120) : undefined,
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

      {dragIndicator !== null && (
        <div
          ref={dragIndicatorRef}
          data-viewport-drag-indicator
          data-viewport-pane-id={dragIndicator.paneId}
          aria-hidden="true"
          className="pointer-events-none fixed z-1000 flex h-8 w-max max-w-64 items-center gap-1.5 rounded-lg bg-card px-2.5 text-sm font-medium text-foreground shadow-(--leika-shadow-floating)"
          style={{
            left: dragIndicatorLeft(dragIndicatorPositionRef.current.clientX),
            top: dragIndicatorTop(dragIndicatorPositionRef.current.clientY),
            cursor: "grabbing",
          }}
        >
          <PaneKindIcon kind={dragIndicator.kind} />
          <span className="truncate">{dragIndicator.title}</span>
        </div>
      )}

      <div aria-live="polite" aria-atomic="true" className="sr-only">
        {announcement}
      </div>
    </div>
  );
}
