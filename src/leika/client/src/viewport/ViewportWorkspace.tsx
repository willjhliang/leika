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
  GRID_EPSILON,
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
  initialViewportLayout,
  isViewportPageReady,
  type ViewportPane,
} from "./ViewportState";
import { WORKSPACE_PADDING, panePositionStyle } from "./workspaceGeometry";
import { PaneKindIcon, ViewportPaneHost } from "./ViewportPaneHost";
import { ViewportDivider } from "./ViewportDivider";
import {
  displayedViewportPage,
  zoomedViewportPaneId,
} from "./viewportSelectors";

const EMPTY_VIEWPORT_LAYOUT = initialViewportLayout();

/** Toggles the zoom of the pane under the pointer or whose header has focus. */
const ZOOM_HOTKEY = "mod+e";

const MODIFIER_KEYS = new Set(["Alt", "Control", "Meta", "Shift"]);

/** Compact panes are one surface: no gap between them and no rounding. */
const COMPACT_PANE_TOKENS = {
  "--leika-pane-gap": "0px",
  "--leika-pane-radius": "0px",
} as React.CSSProperties;

interface DropHint {
  targetPaneId: string;
  region: ViewportDropRegion;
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
  workspaceWidth: number;
  workspaceHeight: number;
}

interface PaneGesture extends GestureBase {
  kind: "pane";
  sourcePaneId: string;
  startGeometry: LayoutGeometry;
  startClientX: number;
  startClientY: number;
  dragStarted: boolean;
  indicatorShown: boolean;
  lastCandidate: ViewportLayout | null;
  lastHint: DropHint | null;
}

interface DividerGesture extends GestureBase {
  kind: "divider";
  divider: DividerGeometry;
  pointerOffset: number;
  lastValidLayout: ViewportLayout;
  lastGridLine: number;
}

type WorkspaceGesture = PaneGesture | DividerGesture;

interface PaneDragIndicator {
  paneId: string;
  title: string;
  kind: ViewportPane["kind"];
}

const paneMoveDirectionFromKey: Partial<
  Record<string, "left" | "right" | "top" | "bottom">
> = {
  ArrowLeft: "left",
  ArrowRight: "right",
  ArrowUp: "top",
  ArrowDown: "bottom",
};

/** The workspace root's content box, which the pane grid divides.
 *
 * Distinct from `useElementSize`: the grid needs integer `clientWidth` /
 * `clientHeight` (scrollbars excluded) less the root's padding, not the
 * fractional border-box rect, so that cell arithmetic lands on whole pixels. */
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
      const next = {
        width:
          root.clientWidth -
          parseFloat(style.paddingLeft) -
          parseFloat(style.paddingRight),
        height:
          root.clientHeight -
          parseFloat(style.paddingTop) -
          parseFloat(style.paddingBottom),
      };
      setSize((current) =>
        current.width === next.width && current.height === next.height
          ? current
          : next,
      );
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(root);
    return () => observer.disconnect();
  }, [rootRef]);

  return size;
}

function geometryTransition(durationMs: number): string {
  return ["left", "top", "width", "height"]
    .map((property) => property + " " + durationMs + "ms ease-out")
    .join(", ");
}

// The indicator is at most 16rem wide (`max-w-64`) and 2rem tall (`h-8`).
function dragIndicatorLeft(clientX: number): string {
  return `clamp(8px, ${clientX + 12}px, calc(100vw - 16rem - 8px))`;
}

function dragIndicatorTop(clientY: number): string {
  return `clamp(8px, ${clientY + 12}px, calc(100vh - 2rem - 8px))`;
}

/** The pane a zoom hotkey means. After keyboard input, the one whose header
 * has focus; after pointer input, the one under the pointer. Either falls
 * back to the other. */
function zoomHotkeyTarget(
  root: HTMLElement,
  keyboardLast: boolean,
): string | null {
  const focused =
    document.activeElement?.closest<HTMLElement>(
      "[data-viewport-pane-header]",
    ) ?? null;
  const focusedPane =
    focused !== null && root.contains(focused)
      ? (focused.dataset.viewportPaneHeader ?? null)
      : null;
  const hovered = root.querySelector<HTMLElement>("[data-viewport-pane]:hover");
  const hoveredPane = hovered?.dataset.viewportPane ?? null;
  return keyboardLast
    ? (focusedPane ?? hoveredPane)
    : (hoveredPane ?? focusedPane);
}

/** Auto-filling split workspace for native image, matplotlib, Plotly, and
 * viser panes. */
export function ViewportWorkspace() {
  const viewer = useViewer();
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
  const [dropHint, setDropHint] = React.useState<DropHint | null>(null);
  const [gestureView, setGestureView] = React.useState<{
    kind: WorkspaceGesture["kind"];
    grid: GridSpec;
    startLayout: ViewportLayout;
    dividerKey?: string;
  } | null>(null);
  const [dragIndicator, setDragIndicator] =
    React.useState<PaneDragIndicator | null>(null);
  const [announcement, setAnnouncement] = React.useState("");
  const motionEnabled = !prefersReducedMotion();
  const paneGeometryTransition = motionEnabled
    ? geometryTransition(gestureView?.kind === "divider" ? 80 : 160)
    : undefined;
  const hintGeometryTransition = motionEnabled
    ? geometryTransition(120)
    : undefined;

  const displayLayout = draftLayout ?? layout;
  // The locked gesture grid is only valid for the layout the gesture started
  // from. A server-driven layout change can land one render before the
  // cancellation effect runs; falling back to a fresh grid keeps that render
  // from violating the new layout's subtree minima.
  const gestureGridIsCurrent =
    gestureView !== null &&
    (draftLayout !== null ||
      sameViewportLayout(gestureView.startLayout, layout));
  const grid = gestureGridIsCurrent
    ? gestureView.grid
    : gridSpecForLayout(displayLayout, workspaceSize);
  const geometry = React.useMemo(
    () => computeLayoutGeometry(displayLayout.root, grid.columns, grid.rows),
    [displayLayout.root, grid.columns, grid.rows],
  );
  const geometryRef = React.useRef(geometry);
  geometryRef.current = geometry;

  const getPane = React.useCallback(
    (paneId: string): ViewportPane | undefined =>
      displayedViewportPage(viewer.useViewport.get())?.panes[paneId],
    [viewer.useViewport],
  );

  const getPaneTitle = React.useCallback(
    (paneId: string | null): string => {
      const pane = paneId === null ? undefined : getPane(paneId);
      return pane === undefined ? "viewport pane" : pane.props.title;
    },
    [getPane],
  );

  const isGestureStale = React.useCallback(
    (gesture: GestureBase): boolean => {
      const state = viewer.useViewport.get();
      const pageId = state.activePageId;
      const page = pageId === null ? undefined : state.pages[pageId];
      return (
        state.interactionEpoch !== gesture.startInteractionEpoch ||
        pageId === null ||
        !isViewportPageReady(state) ||
        page === undefined ||
        !sameViewportLayout(page.layout, gesture.startLayout)
      );
    },
    [viewer.useViewport],
  );

  const positionDragIndicator = React.useCallback(
    (clientX: number, clientY: number) => {
      dragIndicatorPositionRef.current = { clientX, clientY };
      const indicator = dragIndicatorRef.current;
      if (indicator === null) return;
      indicator.style.left = dragIndicatorLeft(clientX);
      indicator.style.top = dragIndicatorTop(clientY);
    },
    [],
  );

  const applyPaneDragPoint = React.useCallback(
    (gesture: PaneGesture, clientX: number, clientY: number) => {
      if (!interactive) return;
      if (!gesture.dragStarted) {
        if (
          !motionExceedsThreshold(
            [gesture.startClientX, gesture.startClientY],
            [clientX, clientY],
          )
        )
          return;
        gesture.dragStarted = true;
      }
      positionDragIndicator(clientX, clientY);
      if (!gesture.indicatorShown) {
        gesture.indicatorShown = true;
        setDragIndicator({
          paneId: gesture.sourcePaneId,
          title: getPaneTitle(gesture.sourcePaneId),
          kind: getPane(gesture.sourcePaneId)?.kind ?? "empty",
        });
      }
      const canvas = canvasRef.current;
      if (
        canvas === null ||
        gesture.grid.cellWidth <= 0 ||
        gesture.grid.cellHeight <= 0
      )
        return;
      const bounds = canvas.getBoundingClientRect();
      const pointerX = (clientX - bounds.left) / gesture.grid.cellWidth;
      const pointerY = (clientY - bounds.top) / gesture.grid.cellHeight;
      const target = Object.entries(gesture.startGeometry.panes).find(
        ([paneId, rect]) =>
          paneId !== gesture.sourcePaneId &&
          pointInsidePane(rect, pointerX, pointerY),
      );
      if (target === undefined) {
        gesture.lastCandidate = null;
        gesture.lastHint = null;
        setDropHint(null);
        return;
      }

      const [targetPaneId, targetRect] = target;
      const region = dropRegionForPoint(targetRect, pointerX, pointerY);
      if (
        gesture.lastHint?.targetPaneId === targetPaneId &&
        gesture.lastHint.region === region
      ) {
        return;
      }
      const candidate = dropViewportPane(
        gesture.startLayout,
        gesture.sourcePaneId,
        targetPaneId,
        region,
      );
      const candidateGrid = gridSpecForLayout(candidate, {
        width: gesture.workspaceWidth,
        height: gesture.workspaceHeight,
      });
      const candidateGeometry = computeLayoutGeometry(
        candidate.root,
        candidateGrid.columns,
        candidateGrid.rows,
      );
      const candidateRect = candidateGeometry.panes[gesture.sourcePaneId];
      if (candidateRect === undefined) {
        gesture.lastCandidate = null;
        gesture.lastHint = null;
        setDropHint(null);
        return;
      }
      const hint = {
        targetPaneId,
        region,
        rect: candidateRect,
        grid: candidateGrid,
      };
      gesture.lastCandidate = candidate;
      gesture.lastHint = hint;
      setDropHint(hint);
    },
    [getPane, getPaneTitle, interactive, positionDragIndicator],
  );

  const applyDividerPoint = React.useCallback(
    (gesture: DividerGesture, clientX: number, clientY: number) => {
      const canvas = canvasRef.current;
      if (!interactive) return;
      if (
        canvas === null ||
        gesture.grid.cellWidth <= 0 ||
        gesture.grid.cellHeight <= 0
      )
        return;
      const bounds = canvas.getBoundingClientRect();
      const pointerCoordinate =
        gesture.divider.direction === "row"
          ? (clientX - bounds.left) / gesture.grid.cellWidth
          : (clientY - bounds.top) / gesture.grid.cellHeight;
      const requestedGridLine = Math.round(
        pointerCoordinate - gesture.pointerOffset,
      );
      const resized = resizeLayoutAtGridLine(
        gesture.startLayout,
        gesture.divider,
        requestedGridLine,
      );
      gesture.lastValidLayout = resized.layout;
      gesture.lastGridLine = resized.gridLine;
      setDraftLayout(resized.layout);
    },
    [interactive],
  );

  const clearGesture = React.useCallback(() => {
    const gesture = gestureRef.current;
    gestureRef.current = null;
    setDraftLayout(null);
    setDropHint(null);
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
        Math.abs(gesture.workspaceWidth - workspaceSize.width) > GRID_EPSILON ||
        Math.abs(gesture.workspaceHeight - workspaceSize.height) > GRID_EPSILON)
    ) {
      clearGesture();
    }
  }, [
    clearGesture,
    interactionEpoch,
    layout,
    interactive,
    workspaceSize.height,
    workspaceSize.width,
  ]);

  React.useEffect(() => clearGesture, [clearGesture]);

  const updatePaneDrag = React.useCallback(
    (event: PointerEvent) => {
      const gesture = gestureRef.current;
      if (gesture?.kind !== "pane") return;
      applyPaneDragPoint(gesture, event.clientX, event.clientY);
    },
    [applyPaneDragPoint],
  );

  const finishPaneDrag = React.useCallback(
    (event: PointerEvent, cancelled: boolean) => {
      const gesture = gestureRef.current;
      if (gesture?.kind !== "pane") return;
      if (!cancelled) {
        applyPaneDragPoint(gesture, event.clientX, event.clientY);
      }
      if (!gesture.dragStarted) {
        clearGesture();
        return;
      }
      const candidate = gesture.lastCandidate;
      const hint = gesture.lastHint;
      const stale = isGestureStale(gesture);
      const sourceTitle = getPaneTitle(gesture.sourcePaneId);
      const targetTitle = getPaneTitle(hint?.targetPaneId ?? null);
      clearGesture();
      if (cancelled) {
        setAnnouncement("Viewport gesture cancelled.");
        return;
      }
      if (
        stale ||
        candidate === null ||
        hint === null ||
        sameViewportLayout(candidate, gesture.startLayout)
      ) {
        return;
      }
      viewer.viewportActions.commitUserLayout(candidate);
      setAnnouncement(
        hint.region === "center"
          ? "Swapped " + sourceTitle + " with " + targetTitle + "."
          : "Moved " +
              sourceTitle +
              " " +
              hint.region +
              " of " +
              targetTitle +
              ".",
      );
    },
    [
      applyPaneDragPoint,
      clearGesture,
      getPaneTitle,
      isGestureStale,
      viewer.viewportActions,
    ],
  );

  const beginPaneDrag = React.useCallback(
    (event: React.PointerEvent<HTMLElement>, paneId: string) => {
      if (
        !rearrangeable ||
        event.button !== 0 ||
        gestureRef.current !== null ||
        grid.cellWidth <= 0 ||
        grid.cellHeight <= 0
      ) {
        return;
      }
      // Lock the current grid for the gesture. Pane docking is preview-only,
      // so pointer-down must never rescale or rearrange the live workspace.
      const gestureGrid = grid;
      // The default stays: the browser focuses the handle as pointer focus,
      // which shows no focus ring until a key is pressed. The header's
      // `select-none` keeps the gesture from selecting text.
      event.stopPropagation();
      // Captured so the gesture keeps its moves over pane iframes.
      tryCapture(event.currentTarget, event.pointerId);
      gestureRef.current = {
        kind: "pane",
        pointerId: event.pointerId,
        grip: event.currentTarget,
        detach: bindPointerGesture(
          updatePaneDrag,
          finishPaneDrag,
          event.pointerId,
        ),
        startLayout: layout,
        startInteractionEpoch: interactionEpoch,
        grid: gestureGrid,
        workspaceWidth: workspaceSize.width,
        workspaceHeight: workspaceSize.height,
        sourcePaneId: paneId,
        startClientX: event.clientX,
        startClientY: event.clientY,
        dragStarted: false,
        indicatorShown: false,
        startGeometry: computeLayoutGeometry(
          layout.root,
          gestureGrid.columns,
          gestureGrid.rows,
        ),
        lastCandidate: null,
        lastHint: null,
      };
      setGestureView({ kind: "pane", grid: gestureGrid, startLayout: layout });
    },
    [
      finishPaneDrag,
      grid,
      interactionEpoch,
      layout,
      rearrangeable,
      updatePaneDrag,
      workspaceSize,
    ],
  );

  const updateDividerResize = React.useCallback(
    (event: PointerEvent) => {
      const gesture = gestureRef.current;
      if (gesture?.kind !== "divider") return;
      applyDividerPoint(gesture, event.clientX, event.clientY);
    },
    [applyDividerPoint],
  );

  const finishDividerResize = React.useCallback(
    (event: PointerEvent, cancelled: boolean) => {
      const gesture = gestureRef.current;
      if (gesture?.kind !== "divider") return;
      if (!cancelled) {
        applyDividerPoint(gesture, event.clientX, event.clientY);
      }
      const nextLayout = gesture.lastValidLayout;
      const gridLine = gesture.lastGridLine;
      const stale = isGestureStale(gesture);
      const axisName = gesture.divider.direction === "row" ? "column" : "row";
      clearGesture();
      if (cancelled) {
        setAnnouncement("Viewport gesture cancelled.");
        return;
      }
      if (stale || sameViewportLayout(nextLayout, gesture.startLayout)) return;
      viewer.viewportActions.commitUserLayout(nextLayout);
      setAnnouncement(
        "Moved viewport divider to " + axisName + " " + gridLine + ".",
      );
    },
    [applyDividerPoint, clearGesture, isGestureStale, viewer.viewportActions],
  );

  const beginDividerResize = React.useCallback(
    (event: React.PointerEvent<HTMLElement>, divider: DividerGeometry) => {
      if (
        !rearrangeable ||
        event.button !== 0 ||
        gestureRef.current !== null ||
        grid.cellWidth <= 0 ||
        grid.cellHeight <= 0
      ) {
        return;
      }
      const canvas = canvasRef.current;
      if (canvas === null) return;
      const bounds = canvas.getBoundingClientRect();
      const pointerCoordinate =
        divider.direction === "row"
          ? (event.clientX - bounds.left) / grid.cellWidth
          : (event.clientY - bounds.top) / grid.cellHeight;
      event.preventDefault();
      event.stopPropagation();
      tryCapture(event.currentTarget, event.pointerId);
      gestureRef.current = {
        kind: "divider",
        pointerId: event.pointerId,
        grip: event.currentTarget,
        detach: bindPointerGesture(
          updateDividerResize,
          finishDividerResize,
          event.pointerId,
        ),
        startLayout: layout,
        startInteractionEpoch: interactionEpoch,
        grid,
        workspaceWidth: workspaceSize.width,
        workspaceHeight: workspaceSize.height,
        divider,
        pointerOffset: pointerCoordinate - divider.coordinate,
        lastValidLayout: layout,
        lastGridLine: divider.coordinate,
      };
      setGestureView({
        kind: "divider",
        grid,
        startLayout: layout,
        dividerKey: divider.key,
      });
    },
    [
      finishDividerResize,
      grid,
      interactionEpoch,
      layout,
      rearrangeable,
      updateDividerResize,
      workspaceSize,
    ],
  );

  const resizeDividerWithKeyboard = React.useCallback(
    (event: React.KeyboardEvent<HTMLElement>, divider: DividerGeometry) => {
      if (!rearrangeable || gestureRef.current !== null) return;
      const negativeKey = divider.direction === "row" ? "ArrowLeft" : "ArrowUp";
      const positiveKey =
        divider.direction === "row" ? "ArrowRight" : "ArrowDown";
      if (event.key !== negativeKey && event.key !== positiveKey) return;
      event.preventDefault();
      event.stopPropagation();
      const step = event.shiftKey ? 4 : 1;
      const requested =
        divider.coordinate + (event.key === negativeKey ? -step : step);
      const resized = resizeLayoutAtGridLine(layout, divider, requested);
      if (sameViewportLayout(resized.layout, layout)) return;
      viewer.viewportActions.commitUserLayout(resized.layout);
      setAnnouncement(
        "Resized " +
          getPaneTitle(divider.beforePaneId) +
          " and " +
          getPaneTitle(divider.afterPaneId) +
          " at " +
          (divider.direction === "row" ? "column " : "row ") +
          resized.gridLine +
          ".",
      );
    },
    [getPaneTitle, layout, rearrangeable, viewer.viewportActions],
  );

  const swapPaneWithKeyboard = React.useCallback(
    (event: React.KeyboardEvent<HTMLElement>, paneId: string) => {
      const direction = paneMoveDirectionFromKey[event.key];
      if (
        !rearrangeable ||
        !event.shiftKey ||
        direction === undefined ||
        gestureRef.current !== null
      ) {
        return;
      }
      const targetPaneId = directionalPaneTarget(
        geometryRef.current.panes,
        paneId,
        direction,
      );
      if (targetPaneId === null) return;
      event.preventDefault();
      event.stopPropagation();
      const nextLayout = dropViewportPane(
        layout,
        paneId,
        targetPaneId,
        "center",
      );
      if (sameViewportLayout(nextLayout, layout)) return;
      viewer.viewportActions.commitUserLayout(nextLayout);
      setAnnouncement(
        "Swapped " +
          getPaneTitle(paneId) +
          " with " +
          getPaneTitle(targetPaneId) +
          ".",
      );
    },
    [getPaneTitle, layout, rearrangeable, viewer.viewportActions],
  );

  const toggleZoom = React.useCallback(
    (paneId: string) => {
      const zoomed = zoomedViewportPaneId(viewer.useViewport.get());
      viewer.viewportActions.setZoomedPane(zoomed === paneId ? null : paneId);
    },
    [viewer],
  );

  // Mod+E zooms a pane and restores it, and Escape restores it. Both are
  // window-level like the command palette's hotkeys, and skip keystrokes typed
  // into fields and any key an open popup, menu or dialog has already handled.
  React.useEffect(() => {
    // Whether the latest navigation input was the keyboard rather than the
    // pointer. Modifiers and the hotkeys themselves do not count.
    let keyboardLast = false;
    const onPointer = () => {
      keyboardLast = false;
    };
    const onKeyDown = (event: KeyboardEvent) => {
      const escape = hotkeyMatches(event, "escape");
      const zoomKey = hotkeyMatches(event, ZOOM_HOTKEY);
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

  const canvasWidth = grid.columns * grid.cellWidth;
  const canvasHeight = grid.rows * grid.cellHeight;
  // Visibility changes layout, not renderer ownership. In particular an iframe
  // must not reconnect, and a video must not lose its time or manual pause.
  const retainedPaneIds = viewer.useViewport(
    (state) => Object.keys(displayedViewportPage(state)?.panes ?? {}),
    (a, b) => a.length === b.length && a.every((id, index) => id === b[index]),
  );

  // The zoomed pane takes the whole grid; the rest keep their slots, hidden.
  const zoomRect: GridRect = {
    x: 0,
    y: 0,
    width: grid.columns,
    height: grid.rows,
  };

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
        overflowX: "hidden",
        overflowY: "hidden",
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
          width: canvasWidth,
          height: canvasHeight,
          minWidth: "100%",
          minHeight: "100%",
          overflow: "hidden",
          // Compact panes share one card surface; comfortable ones sit on
          // the chrome.
          background:
            compact && displayLayout.root !== null ? "var(--card)" : undefined,
        }}
      >
        {retainedPaneIds.map((paneId) => {
          const rect =
            paneId === zoomedPaneId
              ? zoomRect
              : (geometry.panes[paneId] ?? null);
          return (
            <ViewportPaneHost
              key={`${displayPageId ?? "none"}:${paneId}`}
              pageId={displayPageId}
              paneId={paneId}
              rect={rect}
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
              motionEnabled={motionEnabled}
              onHeaderPointerDown={beginPaneDrag}
              onHeaderKeyDown={swapPaneWithKeyboard}
              onToggleZoom={toggleZoom}
            />
          );
        })}

        {zoomedPaneId === null &&
          geometry.dividers.map((divider) => (
            <ViewportDivider
              key={divider.key}
              divider={divider}
              grid={grid}
              compact={compact}
              active={gestureView?.dividerKey === divider.key}
              geometryTransition={paneGeometryTransition}
              beforeTitle={getPaneTitle(divider.beforePaneId)}
              afterTitle={getPaneTitle(divider.afterPaneId)}
              onPointerDown={beginDividerResize}
              onKeyDown={resizeDividerWithKeyboard}
            />
          ))}

        {dropHint !== null && (
          // Where the dragged pane would land, shaped like the card it
          // would become.
          <div
            data-viewport-drop-hint={
              dropHint.region === "center" ? "swap" : "split"
            }
            className="pointer-events-none z-50 rounded-(--leika-pane-radius) bg-primary/10 inset-ring-1 inset-ring-primary/30"
            style={{
              ...panePositionStyle(dropHint.rect, dropHint.grid),
              transition: hintGeometryTransition,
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

      <div
        aria-live="polite"
        aria-atomic="true"
        style={{
          position: "absolute",
          width: 1,
          height: 1,
          padding: 0,
          margin: -1,
          overflow: "hidden",
          clip: "rect(0, 0, 0, 0)",
          whiteSpace: "nowrap",
          border: 0,
        }}
      >
        {announcement}
      </div>
    </div>
  );
}
