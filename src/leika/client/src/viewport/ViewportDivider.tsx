import React from "react";
import { cn } from "../lib/utils";
import {
  GRID_EPSILON,
  type DividerGeometry,
  type GridSpec,
} from "./gridLayout";
import { dividerStripStyle } from "./workspaceGeometry";

/** The resize handle between two panes.
 *
 * Between comfortable cards it is the chrome gap itself, which draws nothing
 * at rest; hover, focus or a drag shows a short bar centred in it. Compact
 * panes abut, so there the divider draws their seam: one hairline on the grid
 * line, which hover, focus or a drag darkens. */
export function ViewportDivider({
  divider,
  grid,
  compact,
  active,
  geometryTransition,
  beforeTitle,
  afterTitle,
  onPointerDown,
  onKeyDown,
}: {
  divider: DividerGeometry;
  grid: GridSpec;
  compact: boolean;
  /** A drag on this divider is in progress. */
  active: boolean;
  geometryTransition: string | undefined;
  beforeTitle: string;
  afterTitle: string;
  onPointerDown: (
    event: React.PointerEvent<HTMLElement>,
    divider: DividerGeometry,
  ) => void;
  onKeyDown: (
    event: React.KeyboardEvent<HTMLElement>,
    divider: DividerGeometry,
  ) => void;
}) {
  const vertical = divider.direction === "row";
  const index = divider.dividerIndex;
  const minimum = Math.ceil(
    divider.coordinate -
      divider.childSpans[index] +
      divider.childMinimums[index] -
      GRID_EPSILON,
  );
  const maximum = Math.floor(
    divider.coordinate +
      divider.childSpans[index + 1] -
      divider.childMinimums[index + 1] +
      GRID_EPSILON,
  );

  return (
    <div
      role="separator"
      tabIndex={0}
      data-viewport-divider={divider.key}
      data-viewport-divider-direction={divider.direction}
      data-active={active || undefined}
      aria-label={"Resize " + beforeTitle + " and " + afterTitle + " panes"}
      aria-orientation={vertical ? "vertical" : "horizontal"}
      aria-valuemin={minimum}
      aria-valuemax={maximum}
      aria-valuenow={divider.coordinate}
      aria-valuetext={(vertical ? "column " : "row ") + divider.coordinate}
      aria-keyshortcuts={
        vertical
          ? "ArrowLeft ArrowRight Shift+ArrowLeft Shift+ArrowRight"
          : "ArrowUp ArrowDown Shift+ArrowUp Shift+ArrowDown"
      }
      onPointerDown={(event) => onPointerDown(event, divider)}
      onKeyDown={(event) => onKeyDown(event, divider)}
      className="group/divider z-30 flex items-center justify-center outline-none"
      style={{
        ...dividerStripStyle(divider, grid),
        cursor: vertical ? "col-resize" : "row-resize",
        touchAction: "none",
        transition: geometryTransition,
      }}
    >
      {compact ? (
        <span
          aria-hidden="true"
          className="pointer-events-none absolute bg-(--leika-hairline) transition-colors duration-150 ease-out group-hover/divider:bg-foreground/20 group-focus-visible/divider:bg-ring group-data-active/divider:bg-foreground/20"
          // On the grid line, the strip's centre. Where the strip starts at a
          // crossing seam, it starts a pixel later so the two never overlap.
          style={
            vertical
              ? {
                  left: "50%",
                  width: 1,
                  top: divider.nodeRect.y > 0 ? 1 : 0,
                  bottom: 0,
                }
              : {
                  top: "50%",
                  height: 1,
                  left: divider.nodeRect.x > 0 ? 1 : 0,
                  right: 0,
                }
          }
        />
      ) : (
        <span
          aria-hidden="true"
          className={cn(
            "pointer-events-none rounded-full bg-foreground/15 opacity-0 transition-opacity duration-150 ease-out",
            "group-hover/divider:opacity-100 group-focus-visible/divider:bg-ring group-focus-visible/divider:opacity-100 group-data-active/divider:opacity-100",
            vertical ? "h-8 max-h-full w-[3px]" : "h-[3px] w-8 max-w-full",
          )}
        />
      )}
    </div>
  );
}
