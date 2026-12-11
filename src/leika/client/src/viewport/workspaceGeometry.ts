import type { CSSProperties } from "react";
import type { DividerGeometry, GridRect, GridSpec } from "./gridLayout";

// Panes are cards with a `--leika-pane-gap` strip of chrome between them and
// around the canvas; compact panes set the gap to zero. A grid line runs down
// the middle of each gap: the workspace pads the canvas by half a gap, and
// each card sits half a gap inside its grid slot, so equal splits make equal
// cards.
export const WORKSPACE_PADDING = "calc(var(--leika-pane-gap) / 2)";
const HALF_GAP = "var(--leika-pane-gap) / 2";
/** A divider is at least this thick to grab, even where the gap is narrower. */
const DIVIDER_HIT = "max(var(--leika-pane-gap), 8px)";

/** Where a grid line falls on screen. Every edge snaps to a whole pixel, or
 * fractional cell sizes would blur it, and two panes sharing a line stay
 * exactly one gap apart. */
export function gridLinePx(line: number, cellSize: number): number {
  return Math.round(line * cellSize);
}

/** A grid slot's whole-pixel box within the canvas, sized from its far edge
 * so rounding cannot change the gap to its neighbours. */
export function paneSlotPx(
  rect: GridRect,
  { cellWidth, cellHeight }: GridSpec,
): { left: number; top: number; width: number; height: number } {
  const left = gridLinePx(rect.x, cellWidth);
  const top = gridLinePx(rect.y, cellHeight);
  return {
    left,
    top,
    width: gridLinePx(rect.x + rect.width, cellWidth) - left,
    height: gridLinePx(rect.y + rect.height, cellHeight) - top,
  };
}

/** A grid slot's card: the slot inset by half a gap on every side. */
export function panePositionStyle(
  rect: GridRect,
  grid: GridSpec,
): CSSProperties {
  const { left, top, width, height } = paneSlotPx(rect, grid);
  return {
    position: "absolute",
    left: `calc(${left}px + ${HALF_GAP})`,
    top: `calc(${top}px + ${HALF_GAP})`,
    width: `calc(${width}px - var(--leika-pane-gap))`,
    height: `calc(${height}px - var(--leika-pane-gap))`,
    visibility:
      grid.cellWidth > 0 && grid.cellHeight > 0 ? "visible" : "hidden",
  };
}

/** A divider's hit area: the gap strip centred on its grid line, running the
 * length of the cards on either side. */
export function dividerStripStyle(
  divider: DividerGeometry,
  { cellWidth, cellHeight }: GridSpec,
): CSSProperties {
  const vertical = divider.direction === "row";
  const { x, y, width, height } = divider.nodeRect;
  const [from, to] = vertical
    ? [gridLinePx(y, cellHeight), gridLinePx(y + height, cellHeight)]
    : [gridLinePx(x, cellWidth), gridLinePx(x + width, cellWidth)];
  const line = gridLinePx(
    divider.coordinate,
    vertical ? cellWidth : cellHeight,
  );
  const across = `calc(${line}px - ${DIVIDER_HIT} / 2)`;
  const start = `calc(${from}px + ${HALF_GAP})`;
  const length = `calc(${to - from}px - var(--leika-pane-gap))`;
  return {
    position: "absolute",
    left: vertical ? across : start,
    top: vertical ? start : across,
    width: vertical ? DIVIDER_HIT : length,
    height: vertical ? length : DIVIDER_HIT,
  };
}
