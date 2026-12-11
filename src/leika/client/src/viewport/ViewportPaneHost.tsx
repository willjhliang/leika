import type React from "react";
import { useState } from "react";
import {
  Box,
  ChartColumn,
  ChartLine,
  Film,
  Image as ImageIcon,
  Maximize2,
  Minimize2,
  SquareDashed,
} from "lucide-react";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { HoverScrollText } from "../components/HoverScrollText";
import { Spinner } from "../components/ui/spinner";
import { cn } from "../lib/utils";
import { useViewer } from "../ViewerContext";
import { type GridRect, type GridSpec, cardStyle } from "./layout";
import { displayedViewportPane, type ViewportPane } from "./ViewportState";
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

const KIND_ICONS = {
  empty: SquareDashed,
  image: ImageIcon,
  matplotlib: ChartColumn,
  plotly: ChartLine,
  video: Film,
  viser: Box,
};

/** The icon a pane's header shows for what it holds. */
export function PaneKindIcon({
  kind,
  className,
}: {
  kind: ViewportPane["kind"];
  className?: string;
}) {
  const Icon = KIND_ICONS[kind];
  return (
    <Icon
      aria-hidden="true"
      className={cn("size-3.5 shrink-0 text-muted-foreground", className)}
    />
  );
}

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
  const [hovered, setHovered] = useState(false);
  if (pane === undefined) return null;

  const placed = rect !== null;
  const title = pane.props.title;
  const loading = pane.refreshPending !== undefined || pane.props.loading;
  const zoomed = zoom === "zoomed";
  const headerHeight = compact ? 24 : 32;
  const ZoomIcon = zoomed ? Minimize2 : Maximize2;
  const fromZoomButton = (event: React.SyntheticEvent) =>
    (event.target as Element).closest("[data-viewport-pane-zoom]") !== null;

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
          // The whole row is the drag handle, except the zoom button.
          onPointerDown={(event) => {
            if (!fromZoomButton(event)) onHeaderPointerDown(event, paneId);
          }}
          onDoubleClick={(event) => {
            if (!fromZoomButton(event)) onToggleZoom(paneId);
          }}
          // Hover tracks the header strip, not the whole pane: with titles
          // hidden, only a pointer over the strip reveals it.
          onPointerEnter={() => setHovered(true)}
          onPointerLeave={() => setHovered(false)}
          className={cn(
            "absolute inset-x-0 top-0 z-20 flex items-center gap-1 bg-card select-none",
            compact ? "pr-0.5 pl-1" : "pr-1 pl-1.5",
            // A drag hides it: the drag preview stands in for it. Hidden
            // titles reveal on hover, and on keyboard focus but not a
            // click's, so they close once the pointer leaves.
            isDragging
              ? "opacity-0"
              : showTitles || hovered
                ? "opacity-100"
                : "opacity-0 has-[:focus-visible]:opacity-100",
          )}
          style={{
            height: headerHeight,
            transition: geometryTransition && `opacity ${FADE_MS}ms ease-out`,
            cursor: zoomed ? undefined : isDragging ? "grabbing" : "grab",
            touchAction: "none",
          }}
        >
          <button
            type="button"
            data-viewport-pane-handle={paneId}
            title={title}
            onKeyDown={(event) => onHeaderKeyDown(event, paneId)}
            className={cn(
              "flex min-w-0 flex-1 items-center rounded-md border border-transparent px-1 text-left text-sm font-medium text-foreground outline-none focus-visible:border-ring",
              compact ? "h-5 gap-1" : "h-6 gap-1.5",
            )}
            style={{ cursor: "inherit" }}
            {...(zoomed
              ? { "aria-label": title }
              : {
                  "aria-label": `Drag ${title} onto another pane: its center swaps, and an edge splits. Shift plus arrow keys swap directionally.`,
                  "aria-keyshortcuts":
                    "Shift+ArrowLeft Shift+ArrowRight Shift+ArrowUp Shift+ArrowDown",
                  "aria-roledescription": "movable split pane",
                })}
          >
            <PaneKindIcon
              kind={pane.kind}
              className={compact ? "size-3" : undefined}
            />
            <HoverScrollText>{title}</HoverScrollText>
          </button>
          <Button
            variant="ghost"
            size="icon-xs"
            className={compact ? "size-5" : undefined}
            data-viewport-pane-zoom={paneId}
            aria-label={`Zoom ${title}`}
            aria-pressed={zoomed}
            aria-keyshortcuts="Meta+E Control+E"
            onClick={() => onToggleZoom(paneId)}
          >
            <ZoomIcon className={compact ? "size-3" : "size-3.5"} />
          </Button>
        </div>
      )}
    </Card>
  );
}
