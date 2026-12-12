import type React from "react";
import { Maximize2, Minimize2 } from "lucide-react";
import { Card } from "../components/ui/card";
import { HoverScrollText } from "../components/HoverScrollText";
import { Spinner } from "../components/ui/spinner";
import { HEADER_CONTROL_CLASS } from "../ControlPanel/headerControl";
import { HeaderIconButton } from "../ControlPanel/PanelPopouts";
import { cn } from "../lib/utils";
import { useViewer } from "../ViewerContext";
import { type GridRect, type GridSpec, cardStyle } from "./layout";
import { displayedViewportPane } from "./ViewportState";
import { PaneContent } from "./ViewportPaneContent";

/** Fades for the header and for panes a zoom hides or reveals, as long as
 * the workspace's pane geometry transition. */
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

/** The title pill and zoom button: the shell's pill and round button,
 * raised on the card's surface so they read over any content. */
const PANE_CHIP =
  "pointer-events-auto bg-card shadow-(--leika-shadow-raised) outline-none hover:bg-[color-mix(in_oklab,var(--card),var(--foreground)_6%)] focus-visible:ring-2 focus-visible:ring-ring/50";

/** One pane's card: its header, content and loading overlay, placed at
 * `rect`, or kept mounted out of sight while `rect` is null. */
export function ViewportPaneHost({
  pageId,
  paneId,
  rect,
  grid,
  zoom,
  geometryTransition,
  isDragging,
  onHeaderPointerDown,
  onHeaderKeyDown,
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
  onHeaderPointerDown: (
    event: React.PointerEvent<HTMLElement>,
    paneId: string,
  ) => void;
  onHeaderKeyDown: (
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
  const compact = viewer.useSettings((state) => state.paneStyle === "compact");
  if (pane === undefined) return null;

  const placed = rect !== null;
  const title = pane.props.title;
  const loading = pane.refreshPending !== undefined || pane.props.loading;
  const zoomed = zoom === "zoomed";
  // The header control's height, with a 4px margin above and below.
  const headerHeight = compact ? 32 : 36;
  const ZoomIcon = zoomed ? Minimize2 : Maximize2;

  return (
    <Card
      data-viewport-pane={placed ? paneId : undefined}
      data-viewport-pane-zoomed={zoomed || undefined}
      role="region"
      aria-label={title}
      aria-hidden={!placed || undefined}
      aria-busy={loading !== false || undefined}
      // Comfortable, a card on the chrome: rounded, outlined by the raised
      // hairline, and clipping its content to its corners. Compact, part of
      // one flat surface whose seams the dividers draw.
      className={cn(
        "group/pane isolate min-h-0 min-w-0 gap-0 overflow-hidden rounded-(--leika-pane-radius) py-0 ring-0",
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
        // With titles on, the header is a row above the content; off, it
        // overlays the content.
        style={{ top: placed && showTitles ? headerHeight : 0 }}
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
          <div
            data-viewport-pane-loading
            role="status"
            aria-live="polite"
            aria-atomic="true"
            aria-label={
              typeof loading === "string" && loading ? loading : "Loading"
            }
            className="absolute inset-0 z-10 flex items-center justify-center gap-2 bg-card p-4 text-center text-sm text-muted-foreground"
          >
            <Spinner aria-hidden="true" className="size-3.5" />
            {typeof loading === "string" && <span>{loading}</span>}
          </div>
        )}
      </div>

      {placed && (
        <div
          data-viewport-pane-header={paneId}
          data-viewport-pane-title={paneId}
          // No strip of its own: a title pill, which is the drag handle, and
          // a round zoom button beside it, over the content or in the row
          // above it.
          className={cn(
            "pointer-events-none absolute inset-x-0 top-0 z-20 flex items-center gap-1 px-1 select-none",
            // A drag hides it: the drag preview stands in for it. Hidden
            // titles reveal while the pointer is over the pane, and on
            // keyboard focus but not a click's, so they close once the
            // pointer leaves.
            isDragging
              ? "opacity-0"
              : showTitles
                ? "opacity-100"
                : "opacity-0 group-hover/pane:opacity-100 has-[:focus-visible]:opacity-100",
          )}
          style={{
            height: headerHeight,
            transition: geometryTransition && `opacity ${FADE_MS}ms ease-out`,
          }}
        >
          <button
            type="button"
            data-viewport-pane-handle={paneId}
            title={title}
            onPointerDown={(event) => onHeaderPointerDown(event, paneId)}
            onDoubleClick={() => onToggleZoom(paneId)}
            onKeyDown={(event) => onHeaderKeyDown(event, paneId)}
            className={cn(
              HEADER_CONTROL_CLASS,
              PANE_CHIP,
              "flex min-w-0 items-center px-2.5 text-left text-sm font-medium text-foreground",
            )}
            style={{
              cursor: zoomed ? undefined : isDragging ? "grabbing" : "grab",
              touchAction: "none",
            }}
            {...(zoomed
              ? { "aria-label": title }
              : {
                  "aria-label": `Drag ${title} onto another pane: its center swaps, and an edge splits. Shift plus arrow keys swap directionally.`,
                  "aria-keyshortcuts":
                    "Shift+ArrowLeft Shift+ArrowRight Shift+ArrowUp Shift+ArrowDown",
                  "aria-roledescription": "movable split pane",
                })}
          >
            <HoverScrollText>{title}</HoverScrollText>
          </button>
          <HeaderIconButton
            className={cn(PANE_CHIP, "shrink-0")}
            data-viewport-pane-zoom={paneId}
            aria-label={`Zoom ${title}`}
            aria-pressed={zoomed}
            aria-keyshortcuts="Meta+E Control+E"
            onClick={() => onToggleZoom(paneId)}
          >
            <ZoomIcon />
          </HeaderIconButton>
        </div>
      )}
    </Card>
  );
}
