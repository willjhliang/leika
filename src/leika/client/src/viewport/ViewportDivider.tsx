import type React from "react";
import { cn } from "../lib/utils";
import { type Divider, type GridSpec, dividerStyle } from "./layout";

/** The resize handle between two panes. Between comfortable cards it is the
 * chrome gap, which shows a short bar on hover, focus or drag. Compact panes
 * abut, so there it draws their seam: a hairline on the grid line, which
 * hover, focus or drag darkens. */
export function ViewportDivider({
  divider,
  grid,
  compact,
  active,
  geometryTransition,
  label,
  onPointerDown,
  onKeyDown,
}: {
  divider: Divider;
  grid: GridSpec;
  compact: boolean;
  /** A drag on this divider is in progress. */
  active: boolean;
  geometryTransition: string | undefined;
  label: string;
  onPointerDown: React.PointerEventHandler<HTMLElement>;
  onKeyDown: React.KeyboardEventHandler<HTMLElement>;
}) {
  const vertical = divider.direction === "row";
  const [back, forward] = vertical
    ? ["ArrowLeft", "ArrowRight"]
    : ["ArrowUp", "ArrowDown"];
  // On the grid line, the strip's centre. Where the strip starts at a
  // crossing seam, the seam starts a pixel later so the two never overlap.
  const seam = vertical
    ? { left: "50%", width: 1, top: divider.nodeRect.y > 0 ? 1 : 0, bottom: 0 }
    : { top: "50%", height: 1, left: divider.nodeRect.x > 0 ? 1 : 0, right: 0 };
  return (
    <div
      role="separator"
      tabIndex={0}
      data-viewport-divider={divider.key}
      data-viewport-divider-direction={divider.direction}
      data-active={active || undefined}
      aria-label={label}
      aria-orientation={vertical ? "vertical" : "horizontal"}
      aria-valuemin={divider.minimum}
      aria-valuemax={divider.maximum}
      aria-valuenow={divider.coordinate}
      aria-valuetext={(vertical ? "column " : "row ") + divider.coordinate}
      aria-keyshortcuts={`${back} ${forward} Shift+${back} Shift+${forward}`}
      onPointerDown={onPointerDown}
      onKeyDown={onKeyDown}
      className="group/divider z-30 flex items-center justify-center outline-none"
      style={{
        ...dividerStyle(divider, grid),
        cursor: vertical ? "col-resize" : "row-resize",
        touchAction: "none",
        transition: geometryTransition,
      }}
    >
      <span
        aria-hidden="true"
        style={compact ? seam : undefined}
        className={cn(
          "pointer-events-none",
          compact
            ? "absolute bg-(--leika-hairline) transition-colors duration-150 ease-out group-hover/divider:bg-foreground/20 group-focus-visible/divider:bg-ring group-data-active/divider:bg-foreground/20"
            : "rounded-full bg-foreground/15 opacity-0 transition-opacity duration-150 ease-out group-hover/divider:opacity-100 group-focus-visible/divider:bg-ring group-focus-visible/divider:opacity-100 group-data-active/divider:opacity-100",
          !compact &&
            (vertical ? "h-8 max-h-full w-[3px]" : "h-[3px] w-8 max-w-full"),
        )}
      />
    </div>
  );
}
