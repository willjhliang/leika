import React from "react";
import {
  Box,
  ChartColumn,
  ChartLine,
  Film,
  Image as ImageIcon,
  Maximize2,
  Minimize2,
  SquareDashed,
  type LucideIcon,
} from "lucide-react";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { HoverScrollText } from "../components/HoverScrollText";
import type { PaneStyle } from "../ClientSettings";
import { cn } from "../lib/utils";
import { useViewer } from "../ViewerContext";
import type { GridRect, GridSpec } from "./gridLayout";
import { panePositionStyle } from "./workspaceGeometry";
import { displayedViewportPage } from "./viewportSelectors";
import type { ViewportPane } from "./ViewportState";
import { ViewportPaneRenderer } from "./ViewportPaneRenderer";
import { ViewportPaneLoadingOverlay } from "./ViewportPaneLoadingOverlay";

/** The header row's height, and the content's offset beneath it, by pane
 * style. */
const PANE_HEADER_PX: Record<PaneStyle, number> = {
  comfortable: 32,
  compact: 24,
};
/** Fades for the header and for panes a zoom hides or reveals, as long as
 * the workspace's pane geometry transition. */
const FADE_MS = 160;

const PANE_KIND_ICONS: Record<ViewportPane["kind"], LucideIcon> = {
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
  const Icon = PANE_KIND_ICONS[kind];
  return (
    <Icon
      aria-hidden="true"
      className={cn("size-3.5 shrink-0 text-muted-foreground", className)}
    />
  );
}

/** How a zoom on the page affects this pane. */
export type PaneZoom = "none" | "zoomed" | "hidden";

export function ViewportPaneHost({
  pageId,
  paneId,
  rect,
  grid,
  zoom,
  geometryTransition,
  isDragging,
  motionEnabled,
  onHeaderPointerDown,
  onHeaderKeyDown,
  onToggleZoom,
}: {
  pageId: string | null;
  paneId: string;
  rect: GridRect | null;
  grid: GridSpec;
  zoom: PaneZoom;
  geometryTransition: string | undefined;
  isDragging: boolean;
  motionEnabled: boolean;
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
  const pane = viewer.useViewport(
    (state) => displayedViewportPage(state, pageId)?.panes[paneId],
  );
  const showPaneTitles = viewer.useSettings((state) => state.showPaneTitles);
  const paneStyle = viewer.useSettings((state) => state.paneStyle);
  const compact = paneStyle === "compact";
  const headerHeight = PANE_HEADER_PX[paneStyle];
  const [isHovered, setIsHovered] = React.useState(false);
  if (pane === undefined) return null;

  const isHiddenHost = rect === null;
  const title = pane.props.title;
  const loading = pane.refreshPending !== undefined ? true : pane.props.loading;
  const isLoading = loading !== false;
  const zoomed = zoom === "zoomed";
  const fades = motionEnabled && geometryTransition !== undefined;
  const transition = fades
    ? [
        geometryTransition,
        `opacity ${FADE_MS}ms ease-out`,
        `visibility ${FADE_MS}ms`,
        // The zoomed card rises at once and stays above its neighbours until
        // it has shrunk back into its slot.
        zoomed ? "z-index 0s" : `z-index 0s ${FADE_MS}ms`,
      ].join(", ")
    : undefined;
  const fromZoomButton = (event: React.SyntheticEvent) =>
    (event.target as Element).closest("[data-viewport-pane-zoom]") !== null;

  return (
    <Card
      data-viewport-pane={isHiddenHost ? undefined : paneId}
      data-viewport-pane-zoomed={zoomed || undefined}
      role="region"
      aria-label={title}
      aria-hidden={isHiddenHost || undefined}
      aria-busy={isLoading || undefined}
      // Comfortable, a card on the chrome: rounded, outlined by the raised
      // hairline, and clipping its content to its corners. Compact, part of
      // one flat surface whose seams the dividers draw.
      className={cn(
        "isolate min-h-0 min-w-0 gap-0 overflow-hidden rounded-(--leika-pane-radius) py-0 ring-0",
        !isHiddenHost && !compact && "shadow-(--leika-shadow-raised)",
      )}
      style={{
        ...(isHiddenHost
          ? {
              position: "absolute" as const,
              left: 0,
              top: 0,
              width: 1,
              height: 1,
              visibility: "hidden" as const,
              pointerEvents: "none" as const,
            }
          : panePositionStyle(rect, grid)),
        // Hidden behind a zoom, a pane keeps its slot and its renderer, so an
        // iframe, plot or player is exactly as it was when the zoom ends.
        ...(zoom === "hidden" && {
          visibility: "hidden" as const,
          opacity: 0,
          pointerEvents: "none" as const,
        }),
        zIndex: zoomed ? 10 : 0,
        minWidth: 0,
        minHeight: 0,
        transition: isHiddenHost ? undefined : transition,
      }}
    >
      <div
        data-viewport-pane-content={paneId}
        style={{
          position: "absolute",
          inset: 0,
          // With titles on, the header is a real row and the content starts
          // beneath it; off, the header overlays the content instead.
          top: !isHiddenHost && showPaneTitles ? headerHeight : 0,
          minWidth: 0,
          minHeight: 0,
          overflow: "hidden",
        }}
      >
        <div
          data-viewport-pane-renderer
          inert={isLoading || undefined}
          // Keep renderer-owned stacking below the sibling loading surface;
          // otherwise a high-z child such as Plotly's modebar can outrank it.
          style={{ position: "absolute", inset: 0, zIndex: 0 }}
        >
          <ViewportPaneRenderer pane={pane} />
        </div>
        {loading === false ? null : (
          <ViewportPaneLoadingOverlay loading={loading} />
        )}
      </div>

      {!isHiddenHost && (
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
          // Hover tracks the header itself, not the whole pane: when titles
          // are hidden, only a pointer over its strip reveals it.
          onPointerEnter={() => setIsHovered(true)}
          onPointerLeave={() => setIsHovered(false)}
          className={cn(
            "absolute inset-x-0 top-0 z-20 flex items-center gap-1 bg-card select-none",
            compact ? "pr-0.5 pl-1" : "pr-1 pl-1.5",
            // A drag hides it whatever the setting says: the header is the
            // thing being dragged, and the drag preview stands in for it.
            // Hidden titles reveal on hover, and on keyboard focus so a
            // keyboard user can see where they are; a click's focus does not
            // keep them open after the pointer leaves.
            isDragging
              ? "opacity-0"
              : showPaneTitles || isHovered
                ? "opacity-100"
                : "opacity-0 has-[:focus-visible]:opacity-100",
          )}
          style={{
            height: headerHeight,
            transition: motionEnabled
              ? `opacity ${FADE_MS}ms ease-out`
              : undefined,
            cursor: zoomed ? undefined : isDragging ? "grabbing" : "grab",
            touchAction: "none",
          }}
        >
          <button
            type="button"
            data-viewport-pane-handle={paneId}
            title={title}
            aria-label={
              zoomed
                ? title
                : "Drag " +
                  title +
                  " onto another pane: its center swaps, and an edge splits. Shift plus arrow keys swap directionally."
            }
            aria-keyshortcuts={
              zoomed
                ? undefined
                : "Shift+ArrowLeft Shift+ArrowRight Shift+ArrowUp Shift+ArrowDown"
            }
            aria-roledescription={zoomed ? undefined : "movable split pane"}
            onKeyDown={(event) => onHeaderKeyDown(event, paneId)}
            className={cn(
              "flex min-w-0 flex-1 items-center rounded-md border border-transparent px-1 text-left text-sm font-medium text-foreground outline-none focus-visible:border-ring",
              compact ? "h-5 gap-1" : "h-6 gap-1.5",
            )}
            style={{ cursor: "inherit" }}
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
            aria-label={"Zoom " + title}
            aria-pressed={zoomed}
            aria-keyshortcuts="Meta+E Control+E"
            onClick={() => onToggleZoom(paneId)}
          >
            {zoomed ? (
              <Minimize2 className={compact ? "size-3" : "size-3.5"} />
            ) : (
              <Maximize2 className={compact ? "size-3" : "size-3.5"} />
            )}
          </Button>
        </div>
      )}
    </Card>
  );
}
