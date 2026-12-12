import type React from "react";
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
import { displayedViewportPane, paneName } from "./ViewportState";
import { PaneContent, PaneLoading } from "./ViewportPaneContent";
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

/** One pane's card: its content, loading overlay and title row, placed at
 * `rect`, or kept mounted out of sight while `rect` is null. */
export function ViewportPaneHost({
  pageId,
  paneId,
  rect,
  grid,
  zoom,
  geometryTransition,
  isDragging,
  onTitlePointerDown,
  onTitleKeyDown,
  onToggleZoom,
}: {
  pageId: string | null;
  paneId: string;
  rect: GridRect | null;
  grid: GridSpec;
  /** How a zoom on the page affects this pane. */
  zoom: "none" | "zoomed" | "hidden";
  /** Undefined when the viewer prefers reduced motion. */
  geometryTransition: string | undefined;
  isDragging: boolean;
  /** A press on the pane's drag handle. */
  onTitlePointerDown: (
    event: React.PointerEvent<HTMLElement>,
    paneId: string,
  ) => void;
  /** A key on the pane's drag handle. */
  onTitleKeyDown: (
    event: React.KeyboardEvent<HTMLElement>,
    paneId: string,
  ) => void;
  onToggleZoom: (paneId: string) => void;
}) {
  const viewer = useViewer();
  const pane = viewer.useViewport((state) =>
    displayedViewportPane(state, pageId, paneId),
  );
  const showTitles = viewer.useSettings((state) => state.showPaneTitles);
  const compact = viewer.useSettings((state) => state.style === "compact");
  if (pane === undefined) return null;

  const placed = rect !== null;
  const title = pane.props.title;
  const name = paneName(pane);
  const loading = pane.refreshPending !== undefined || pane.props.loading;
  const zoomed = zoom === "zoomed";
  const ZoomIcon = zoomed ? Minimize2 : Maximize2;
  /** The drag handle's behavior and name, whichever shape it takes. */
  const handle = {
    "data-viewport-pane-handle": paneId,
    onPointerDown: (event: React.PointerEvent<HTMLElement>) =>
      onTitlePointerDown(event, paneId),
    onDoubleClick: () => onToggleZoom(paneId),
    onKeyDown: (event: React.KeyboardEvent<HTMLElement>) =>
      onTitleKeyDown(event, paneId),
    style: {
      cursor: zoomed ? undefined : isDragging ? "grabbing" : "grab",
      touchAction: "none",
    },
    ...(zoomed
      ? { "aria-label": name }
      : {
          "aria-label": `Drag ${name} onto another pane: its center swaps, and an edge splits. Shift plus arrow keys swap directionally.`,
          "aria-keyshortcuts":
            "Shift+ArrowLeft Shift+ArrowRight Shift+ArrowUp Shift+ArrowDown",
          "aria-roledescription": "movable split pane",
        }),
  };

  return (
    <Card
      data-viewport-pane={placed ? paneId : undefined}
      data-viewport-pane-zoomed={zoomed || undefined}
      data-leika-reveal-region
      role="region"
      aria-label={name}
      aria-hidden={!placed || undefined}
      aria-busy={loading !== false || undefined}
      // Comfortable, a card on the chrome: rounded, outlined by the raised
      // hairline, and clipping its content to its corners. Compact, part of
      // one flat surface whose seams the dividers draw.
      className={cn(
        "isolate min-h-0 min-w-0 gap-0 overflow-hidden rounded-(--leika-pane-radius) py-0 ring-0",
        placed && !compact && "shadow-(--leika-shadow-raised)",
      )}
      style={{
        ...(placed ? cardStyle(rect, grid) : UNPLACED_STYLE),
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
                `opacity ${FADE_MS}ms ease-out`,
                `visibility ${FADE_MS}ms`,
                // The zoomed card rises at once and stays above its
                // neighbours until it has shrunk back into its slot.
                zoomed ? "z-index 0s" : `z-index 0s ${FADE_MS}ms`,
              ].join(", ")
            : undefined,
      }}
    >
      <div
        data-viewport-pane-content={paneId}
        className="absolute inset-0 overflow-hidden"
      >
        <div
          data-viewport-pane-renderer
          inert={loading !== false || undefined}
          // A stacking context below the loading overlay, which a renderer's
          // own high z-index content (such as Plotly's modebar) cannot escape.
          className="absolute inset-0 z-0"
        >
          <PaneContent pane={pane} />
        </div>
        {loading !== false && (
          <PaneLoading
            message={typeof loading === "string" ? loading : null}
            className="z-10"
          />
        )}
      </div>

      {placed && (
        <div
          data-viewport-pane-title={paneId}
          // Over the content's top-left corner: the drag handle, which is a
          // title pill or, untitled, a round grip, and a round zoom button
          // beside it.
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
              title={title}
              {...handle}
              className={cn(
                HEADER_CONTROL_CLASS,
                RAISED_CONTROL_CLASS,
                "flex min-w-0 items-center px-2.5 text-left text-sm font-medium text-foreground",
              )}
            >
              <HoverScrollText>{title}</HoverScrollText>
            </button>
          ) : (
            <HeaderIconButton
              {...handle}
              className={cn(RAISED_CONTROL_CLASS, "shrink-0")}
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
            onClick={() => onToggleZoom(paneId)}
          >
            <ZoomIcon />
          </HeaderIconButton>
        </div>
      )}
    </Card>
  );
}
