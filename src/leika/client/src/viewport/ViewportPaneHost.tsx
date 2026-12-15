import React from "react";
import { GripVertical, Maximize2, Minimize2 } from "lucide-react";
import { Card } from "../components/ui/card";
import { HoverScrollText } from "../components/HoverScrollText";
import {
  HEADER_CONTROL_CLASS,
  RAISED_CONTROL_CLASS,
} from "../ControlPanel/headerControl";
import { HeaderIconButton } from "../ControlPanel/PanelPopouts";
import { cn } from "../lib/utils";
import { isMac } from "../utils/platform";
import { useViewer } from "../ViewerContext";
import { type GridRect, type GridSpec, cardStyle } from "./layout";
import { paneTitle, type ViewportPane } from "./ViewportState";
import {
  ViewportPageContext,
  useFrozenView,
  useViewportPage,
} from "./ViewportPageContext";
import { PaneContent, PaneStatus } from "./ViewportPaneContent";
import { PANE_OVERLAY_ROW } from "./paneOverlay";

/** The fade for panes a zoom hides or reveals, as long as the workspace's
 * pane geometry transition. */
const FADE_MS = 160;

/** A pane that is not laid out keeps its renderer mounted out of sight. */
const UNPLACED_STYLE: React.CSSProperties = {
  position: "absolute",
  left: 0,
  top: 0,
  width: 1,
  height: 1,
  visibility: "hidden",
  pointerEvents: "none",
};

/** What a pane's title row does, the same functions for every pane and
 * every render, so moving or resizing panes re-renders only their cards. */
export interface PaneTitleHandlers {
  /** A press on the pane's drag handle. */
  pointerDown: (paneId: string, event: React.PointerEvent<HTMLElement>) => void;
  /** A key on the pane's drag handle. */
  keyDown: (paneId: string, event: React.KeyboardEvent<HTMLElement>) => void;
  /** A double-click on the handle or a click on the zoom button. */
  toggleZoom: (paneId: string, event: React.MouseEvent<HTMLElement>) => void;
}

const sameRect = (a: GridRect | null, b: GridRect | null) =>
  a === b ||
  (a !== null &&
    b !== null &&
    a.x === b.x &&
    a.y === b.y &&
    a.width === b.width &&
    a.height === b.height);

/** One pane's card on its page: its title row, content and loading overlay,
 * placed at `rect`, or kept mounted out of sight while `rect` is null.
 * Memoized, with `rect` compared by value, so a page render that leaves the
 * pane's place alone, as a divider drag does its neighbors', skips it. */
export const ViewportPaneHost = React.memo(PaneHost, (previous, next) =>
  (Object.keys(next) as (keyof typeof next)[]).every((key) =>
    key === "rect"
      ? sameRect(previous.rect, next.rect)
      : Object.is(previous[key], next[key]),
  ),
);

function PaneHost({
  paneId,
  name,
  handleDescription,
  rect,
  grid,
  zoom,
  geometryTransition,
  isDragging,
  handlers,
}: {
  paneId: string;
  /** What labels call the pane: its title, or its kind and number. */
  name: string;
  /** The ID of the drag handle's instructions. */
  handleDescription: string;
  rect: GridRect | null;
  grid: GridSpec;
  /** How a zoom on the page affects this pane. */
  zoom: "none" | "zoomed" | "hidden";
  /** Undefined when a change lands at once: under reduced motion, and for
   * keyboard moves and workspace resizes. */
  geometryTransition: string | undefined;
  isDragging: boolean;
  handlers: PaneTitleHandlers;
}) {
  const viewer = useViewer();
  const page = useViewportPage();
  // Behind another pane's zoom, the pane is out of sight like a hidden page's.
  const useViewport = useFrozenView(page.useViewport, zoom === "hidden");
  const scope = React.useMemo(
    () => ({ ...page, useViewport }),
    [page, useViewport],
  );
  const pane = useViewport((state) => state.pages[page.pageId]?.panes[paneId]);
  const showTitles = viewer.useSettings((state) => state.showPaneTitles);
  if (pane === undefined) return null;

  const placed = rect !== null;
  const box = placed ? cardStyle(rect, grid) : UNPLACED_STYLE;
  const loading = pane.refreshPending !== undefined || pane.props.loading;
  const zoomed = zoom === "zoomed";

  return (
    <Card
      data-viewport-pane={placed ? paneId : undefined}
      data-viewport-pane-zoomed={zoomed || undefined}
      data-leika-reveal-region
      role="region"
      aria-label={name}
      aria-hidden={!placed || undefined}
      aria-busy={loading !== false || undefined}
      // A card on the chrome, clipping its content to its corners, drawn by
      // the pane tokens: comfortable, rounded and raised; Compact, part of
      // one flat surface whose seams the dividers draw.
      className={cn(
        "isolate min-h-0 min-w-0 gap-0 overflow-hidden rounded-(--leika-pane-radius) py-0 ring-0",
        placed && "shadow-(--leika-pane-shadow)",
      )}
      style={{
        ...box,
        // Hidden behind a zoom, a pane keeps its slot and its renderer, so an
        // iframe, plot or player is exactly as it was when the zoom ends.
        ...(zoom === "hidden" && {
          visibility: "hidden",
          opacity: 0,
          pointerEvents: "none",
        }),
        zIndex: zoomed ? 10 : 0,
        transition:
          placed && geometryTransition !== undefined
            ? [
                geometryTransition,
                `opacity ${FADE_MS}ms var(--ease-out)`,
                `visibility ${FADE_MS}ms`,
                // The zoomed card rises at once and stays above its
                // neighbors until it has shrunk back into its slot.
                zoomed ? "z-index 0s" : `z-index 0s ${FADE_MS}ms`,
              ].join(", ")
            : undefined,
      }}
    >
      {placed && (
        <PaneTitleRow
          paneId={paneId}
          name={name}
          title={paneTitle(pane)}
          handleDescription={handleDescription}
          zoomed={zoomed}
          isDragging={isDragging}
          showTitles={showTitles}
          handlers={handlers}
        />
      )}

      {/* The content takes the card's new size at once, from its top-left
       * corner, so an easing card clips it instead of resizing it every
       * frame: a plot, scene or video resizes once per change. */}
      <div
        data-viewport-pane-content={paneId}
        className="absolute top-0 left-0 overflow-hidden"
        style={{ width: box.width, height: box.height }}
      >
        <ViewportPageContext value={scope}>
          <PaneBody pane={pane} name={name} loading={loading} />
        </ViewportPageContext>
      </div>
    </Card>
  );
}

/** A pane's content and its loading overlay, which a move or resize of the
 * card leaves alone. */
const PaneBody = React.memo(function PaneBody({
  pane,
  name,
  loading,
}: {
  pane: ViewportPane;
  name: string;
  loading: string | boolean;
}) {
  return (
    <>
      <div
        data-viewport-pane-renderer
        inert={loading !== false || undefined}
        // A stacking context below the loading overlay, which a renderer's
        // own high z-index content (such as Plotly's modebar) cannot escape.
        className="absolute inset-0 z-0"
      >
        <PaneContent pane={pane} name={name} />
      </div>
      {loading !== false && (
        <PaneStatus
          message={typeof loading === "string" ? loading : null}
          className="z-10"
        />
      )}
    </>
  );
});

/** Over the content's top-left corner, and before it so Tab reaches it
 * first: the drag handle, which is a title pill or, untitled, a round grip,
 * and a round zoom button beside it. A move or resize of the card leaves it
 * alone. */
const PaneTitleRow = React.memo(function PaneTitleRow({
  paneId,
  name,
  title,
  handleDescription,
  zoomed,
  isDragging,
  showTitles,
  handlers,
}: {
  paneId: string;
  name: string;
  title: string | null;
  handleDescription: string;
  zoomed: boolean;
  isDragging: boolean;
  showTitles: boolean;
  handlers: PaneTitleHandlers;
}) {
  const ZoomIcon = zoomed ? Minimize2 : Maximize2;
  const toggleZoom = (event: React.MouseEvent<HTMLElement>) =>
    handlers.toggleZoom(paneId, event);
  /** The drag handle's behavior and name, whichever shape it takes. A press
   * leaves it in place; the workspace then moves it with the pointer, until
   * the drag preview takes its place. */
  const handle = {
    "data-viewport-pane-handle": paneId,
    onPointerDown: (event: React.PointerEvent<HTMLElement>) =>
      handlers.pointerDown(paneId, event),
    onDoubleClick: toggleZoom,
    onKeyDown: (event: React.KeyboardEvent<HTMLElement>) =>
      handlers.keyDown(paneId, event),
    style: {
      cursor: zoomed ? undefined : isDragging ? "grabbing" : "grab",
      touchAction: "none",
    },
    "aria-label": name,
    ...(!zoomed && {
      "aria-describedby": handleDescription,
      "aria-keyshortcuts":
        "Shift+ArrowLeft Shift+ArrowRight Shift+ArrowUp Shift+ArrowDown",
      "aria-roledescription": "movable split pane",
    }),
  };
  return (
    <div
      data-viewport-pane-title={paneId}
      className={cn(
        PANE_OVERLAY_ROW,
        "top-0 z-20 select-none",
        // A drag hides it: the drag preview stands in for it. Otherwise
        // the pane reveals it, unless the Pane titles setting keeps it
        // shown.
        isDragging ? "opacity-0" : !showTitles && "reveal-overlay",
      )}
    >
      {title ? (
        <button
          type="button"
          {...handle}
          className={cn(
            HEADER_CONTROL_CLASS,
            RAISED_CONTROL_CLASS,
            "flex min-w-0 items-center px-2.5 text-left text-sm",
          )}
        >
          <HoverScrollText>{title}</HoverScrollText>
        </button>
      ) : (
        <HeaderIconButton
          {...handle}
          // Unlike a button, a handle neither sinks under a press nor eases
          // after the pointer.
          className={cn(
            RAISED_CONTROL_CLASS,
            "shrink-0 transition-colors active:not-aria-[haspopup]:translate-y-0",
          )}
        >
          <GripVertical />
        </HeaderIconButton>
      )}
      <HeaderIconButton
        className={cn(RAISED_CONTROL_CLASS, "shrink-0")}
        data-viewport-pane-zoom={paneId}
        aria-label={`Zoom ${name}`}
        aria-pressed={zoomed}
        aria-keyshortcuts="Meta+E Control+E"
        hint={`${zoomed ? "Restore layout" : "Zoom"} (${isMac ? "⌘E" : "Ctrl+E"})`}
        onClick={toggleZoom}
      >
        <ZoomIcon />
      </HeaderIconButton>
    </div>
  );
});
