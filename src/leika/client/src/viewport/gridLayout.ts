import type { CSSProperties } from "react";
import {
  ViewportDropRegion,
  ViewportLayout,
  ViewportLayoutNode,
  ViewportSplitDirection,
  normalizeViewportWeights,
} from "./layoutModel";

// LCM(2..6): splitting either full axis into 2-6 equal panes lands exactly on
// integer grid lines, regardless of the workspace's aspect ratio.
const NOMINAL_GRID_DIVISIONS = 60;
const MIN_PANE_COLUMNS = 4;
const MIN_PANE_ROWS = 3;
const DROP_EDGE_FRACTION = 0.25;

export interface WorkspaceSize {
  width: number;
  height: number;
}

export interface GridRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface GridSpec {
  columns: number;
  rows: number;
  cellWidth: number;
  cellHeight: number;
}

/** The grid line between two children of a split. Every value is in whole
 * grid cells. */
export interface DividerGeometry {
  key: string;
  /** The split's child-index path from the root. */
  path: readonly number[];
  /** The child before the divider. */
  index: number;
  direction: ViewportSplitDirection;
  /** The split's rectangle. */
  nodeRect: GridRect;
  coordinate: number;
  /** How far the divider can move before a child gets below its minimum. */
  minimum: number;
  maximum: number;
  /** Every child's span along the split. */
  spans: number[];
  beforePaneId: string;
  afterPaneId: string;
}

export interface LayoutGeometry {
  panes: Record<string, GridRect>;
  dividers: DividerGeometry[];
}

function clamp(value: number, minimum: number, maximum: number): number {
  return Math.min(maximum, Math.max(minimum, value));
}

function minimumSubtreeSpan(
  node: ViewportLayoutNode,
  axis: ViewportSplitDirection,
): number {
  if (node.type === "pane") {
    return axis === "row" ? MIN_PANE_COLUMNS : MIN_PANE_ROWS;
  }
  const spans = node.children.map((child) => minimumSubtreeSpan(child, axis));
  return node.direction === axis
    ? spans.reduce((sum, span) => sum + span, 0)
    : Math.max(...spans);
}

/** Fit a 60 x 60 grid to the workspace with independent axis scales. Dense
 * layouts grow an axis in multiples of 60, which keeps equal splits exact
 * while every subtree gets its minimum span. */
export function gridSpecForLayout(
  layout: ViewportLayout,
  workspace: WorkspaceSize,
): GridSpec {
  const lines = (axis: ViewportSplitDirection): number => {
    const minimum =
      layout.root === null ? 0 : minimumSubtreeSpan(layout.root, axis);
    return (
      Math.max(1, Math.ceil(minimum / NOMINAL_GRID_DIVISIONS)) *
      NOMINAL_GRID_DIVISIONS
    );
  };
  const columns = lines("row");
  const rows = lines("column");
  const measured = workspace.width > 0 && workspace.height > 0;
  return {
    columns,
    rows,
    cellWidth: measured ? workspace.width / columns : 0,
    cellHeight: measured ? workspace.height / rows : 0,
  };
}

/** Divide `total` grid cells by weight, keeping each child's minimum. */
function allocateGridSpans(
  total: number,
  weights: readonly number[],
  minimums: readonly number[],
): number[] {
  const normalized = normalizeViewportWeights(weights, minimums.length);
  const spans: number[] = [];
  let consumed = 0;
  let remainingMinimum = minimums.reduce((sum, span) => sum + span, 0);
  let cumulativeWeight = 0;
  for (let index = 0; index < minimums.length - 1; index++) {
    remainingMinimum -= minimums[index];
    cumulativeWeight += normalized[index];
    const end = clamp(
      Math.round(total * cumulativeWeight),
      consumed + minimums[index],
      total - remainingMinimum,
    );
    spans.push(end - consumed);
    consumed = end;
  }
  spans.push(total - consumed);
  return spans;
}

function firstPaneId(node: ViewportLayoutNode): string {
  return node.type === "pane" ? node.pane_id : firstPaneId(node.children[0]);
}

/** Resolve layout weights to integer internal grid lines and pane rectangles. */
export function computeLayoutGeometry(
  root: ViewportLayoutNode | null,
  columns: number,
  rows: number,
): LayoutGeometry {
  const panes = Object.create(null) as Record<string, GridRect>;
  const dividers: DividerGeometry[] = [];

  const visit = (
    node: ViewportLayoutNode,
    rect: GridRect,
    path: number[],
  ): void => {
    if (node.type === "pane") {
      panes[node.pane_id] = rect;
      return;
    }
    const row = node.direction === "row";
    const minimums = node.children.map((child) =>
      minimumSubtreeSpan(child, node.direction),
    );
    const spans = allocateGridSpans(
      row ? rect.width : rect.height,
      node.weights,
      minimums,
    );
    let offset = row ? rect.x : rect.y;
    node.children.forEach((child, index) => {
      visit(
        child,
        row
          ? { ...rect, x: offset, width: spans[index] }
          : { ...rect, y: offset, height: spans[index] },
        [...path, index],
      );
      offset += spans[index];
      if (index === node.children.length - 1) return;
      dividers.push({
        key: path.join(".") + ":" + index,
        path,
        index,
        direction: node.direction,
        nodeRect: rect,
        coordinate: offset,
        minimum: offset - spans[index] + minimums[index],
        maximum: offset + spans[index + 1] - minimums[index + 1],
        spans,
        beforePaneId: firstPaneId(child),
        afterPaneId: firstPaneId(node.children[index + 1]),
      });
    });
  };

  if (root !== null)
    visit(root, { x: 0, y: 0, width: columns, height: rows }, []);
  return { panes, dividers };
}

export function pointInsidePane(rect: GridRect, x: number, y: number): boolean {
  return (
    x >= rect.x &&
    x < rect.x + rect.width &&
    y >= rect.y &&
    y < rect.y + rect.height
  );
}

/** The edge of `rect` within a quarter of its size nearest the point, else
 * its center. */
export function dropRegionForPoint(
  rect: GridRect,
  x: number,
  y: number,
): ViewportDropRegion {
  const relativeX = (x - rect.x) / rect.width;
  const relativeY = (y - rect.y) / rect.height;
  const edges: [ViewportDropRegion, number][] = [
    ["left", relativeX],
    ["right", 1 - relativeX],
    ["top", relativeY],
    ["bottom", 1 - relativeY],
  ];
  const [region, distance] = edges.reduce((nearest, edge) =>
    edge[1] < nearest[1] ? edge : nearest,
  );
  return distance < DROP_EDGE_FRACTION ? region : "center";
}

export function directionalPaneTarget(
  panes: Record<string, GridRect>,
  sourcePaneId: string,
  direction: "left" | "right" | "top" | "bottom",
): string | null {
  const source = panes[sourcePaneId];
  if (source === undefined) return null;
  const sourceX = source.x + source.width / 2;
  const sourceY = source.y + source.height / 2;
  const horizontal = direction === "left" || direction === "right";
  const sign = direction === "left" || direction === "top" ? -1 : 1;
  const candidates = Object.entries(panes).flatMap(([paneId, rect]) => {
    if (paneId === sourcePaneId) return [];
    const deltaX = rect.x + rect.width / 2 - sourceX;
    const deltaY = rect.y + rect.height / 2 - sourceY;
    const primary = (horizontal ? deltaX : deltaY) * sign;
    if (primary <= 0) return [];
    const cross = horizontal ? deltaY : deltaX;
    return [{ paneId, distance: primary * primary + cross * cross }];
  });
  // Ties break by code unit, the same in every locale.
  candidates.sort(
    (left, right) =>
      left.distance - right.distance || (left.paneId < right.paneId ? -1 : 1),
  );
  return candidates[0]?.paneId ?? null;
}

/** `node` with the split at `path` below it reweighted to `spans`. `path`
 * and `spans` come from this layout's own geometry. */
function withSplitSpans(
  node: ViewportLayoutNode,
  path: readonly number[],
  spans: readonly number[],
): ViewportLayoutNode {
  if (node.type === "pane") return node;
  if (path.length === 0)
    return { ...node, weights: normalizeViewportWeights(spans) };
  const children = [...node.children];
  children[path[0]] = withSplitSpans(children[path[0]], path.slice(1), spans);
  return { ...node, children };
}

/** Move a divider to an integer grid line within its bounds. */
export function resizeLayoutAtGridLine(
  layout: ViewportLayout,
  divider: DividerGeometry,
  requestedGridLine: number,
): { layout: ViewportLayout; gridLine: number } {
  const gridLine = clamp(requestedGridLine, divider.minimum, divider.maximum);
  if (gridLine === divider.coordinate) return { layout, gridLine };
  const spans = [...divider.spans];
  spans[divider.index] += gridLine - divider.coordinate;
  spans[divider.index + 1] -= gridLine - divider.coordinate;
  return {
    layout: {
      ...layout,
      root: withSplitSpans(layout.root!, divider.path, spans),
    },
    gridLine,
  };
}

// On screen, panes are cards with a `--leika-pane-gap` strip of chrome between
// them and around the canvas; compact panes set the gap to zero. A grid line
// runs down the middle of each gap: the workspace pads the canvas by half a
// gap, and each card sits half a gap inside its grid slot, so equal splits
// make equal cards.
export const WORKSPACE_PADDING = "calc(var(--leika-pane-gap) / 2)";
const HALF_GAP = "var(--leika-pane-gap) / 2";
/** A divider is at least this thick to grab, even where the gap is narrower. */
const DIVIDER_HIT = "max(var(--leika-pane-gap), 8px)";

/** Where a grid line falls on screen. Every edge snaps to a whole pixel, or
 * fractional cell sizes would blur it, and two panes sharing a line stay
 * exactly one gap apart. */
function gridLinePx(line: number, cellSize: number): number {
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
