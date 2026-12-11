import type { CSSProperties } from "react";
import type { DividerGeometry, GridRect, GridSpec } from "./gridLayout";

/** Panes are cards with a `--leika-pane-gap` strip of window chrome between
 * neighbours and around the canvas edge. The compact pane style sets the gap
 * to zero, which makes the same geometry tile the canvas edge to edge.
 *
 * The gap lives outside the grid math. The workspace pads the canvas by half
 * a gap, and each card sits half a gap inside its grid slot, so a grid line
 * runs down the middle of every gap, equal splits still make equal cards, and
 * the outer edge gets the same gap as a seam. */
export const WORKSPACE_PADDING = "calc(var(--leika-pane-gap) / 2)";
const HALF_GAP = "var(--leika-pane-gap) / 2";
/** A divider is at least this thick to grab, centred on its grid line, even
 * where the gap is narrower. */
const DIVIDER_HIT = "max(var(--leika-pane-gap), 8px)";

/** Where a grid line falls on screen, snapped to a whole pixel.
 *
 * Each axis's cell size is rarely integral, so raw `line * cellSize` puts
 * edges on fractions of a pixel, which renders blurred. Every edge goes
 * through here, so two panes that share a grid line stay exactly one gap
 * apart. */
export function gridLinePx(line: number, cellSize: number): number {
  return Math.round(line * cellSize);
}

/** A grid slot's whole-pixel box within the canvas. */
export function paneSlotPx(
  rect: GridRect,
  { cellWidth, cellHeight }: GridSpec,
): { left: number; top: number; width: number; height: number } {
  const left = gridLinePx(rect.x, cellWidth);
  const top = gridLinePx(rect.y, cellHeight);
  // Sized from the far edge rather than the span, so rounding cannot change
  // the gap between neighbours.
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
  const { cellWidth, cellHeight } = grid;
  return {
    position: "absolute",
    left: `calc(${left}px + ${HALF_GAP})`,
    top: `calc(${top}px + ${HALF_GAP})`,
    width: `calc(${width}px - var(--leika-pane-gap))`,
    height: `calc(${height}px - var(--leika-pane-gap))`,
    visibility: cellWidth > 0 && cellHeight > 0 ? "visible" : "hidden",
  };
}

/** A divider's hit area: the gap strip between the cards on either side of
 * its grid line, widened to a grabbable minimum, and running the length of
 * their shared edge. */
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
