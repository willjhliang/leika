import React from "react";
import { cn } from "../lib/utils";
import { type Divider, type GridSpec, dividerStyle } from "./layout";

/** What a divider does, the same functions for every divider and every
 * render, so a render that leaves a divider alone skips it. */
export interface DividerHandlers {
  pointerDown: (
    divider: Divider,
    event: React.PointerEvent<HTMLElement>,
  ) => void;
  keyDown: (divider: Divider, event: React.KeyboardEvent<HTMLElement>) => void;
}

/** The resize handle between two panes: the chrome gap between comfortable
 * cards, or the hairline seam compact panes share. The pointer learns of it
 * from the resize cursor alone; keyboard focus marks it in the ring color,
 * as a short bar in the gap or along the seam. */
export const ViewportDivider = React.memo(function ViewportDivider({
  divider,
  grid,
  compact,
  geometryTransition,
  label,
  valueText,
  handlers,
}: {
  divider: Divider;
  grid: GridSpec;
  compact: boolean;
  geometryTransition: string | undefined;
  label: string;
  /** Each side's share of the split, which screen readers read as its value. */
  valueText: string;
  handlers: DividerHandlers;
}) {
  const vertical = divider.direction === "row";
  const [back, forward] = vertical
    ? ["ArrowLeft", "ArrowRight"]
    : ["ArrowUp", "ArrowDown"];
  // On the grid line, the strip's center. Where the strip starts at a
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
      aria-label={label}
      aria-orientation={vertical ? "vertical" : "horizontal"}
      aria-valuemin={divider.minimum}
      aria-valuemax={divider.maximum}
      aria-valuenow={divider.coordinate}
      aria-valuetext={valueText}
      aria-keyshortcuts={`${back} ${forward} Shift+${back} Shift+${forward}`}
      onPointerDown={(event) => handlers.pointerDown(divider, event)}
      onKeyDown={(event) => handlers.keyDown(divider, event)}
      // A finger needs a wider strip than the gap; it overlaps the cards'
      // edges, unseen.
      className="group/divider z-30 flex items-center justify-center outline-none pointer-coarse:[--leika-divider-hit:24px]"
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
            ? "absolute bg-(--leika-hairline) group-focus-visible/divider:bg-ring"
            : "rounded-full bg-ring opacity-0 group-focus-visible/divider:opacity-100",
          !compact &&
            (vertical ? "h-8 max-h-full w-[3px]" : "h-[3px] w-8 max-w-full"),
        )}
      />
    </div>
  );
});
