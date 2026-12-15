// The workspace layout, a tree of splits whose leaves name panes by ID so it
// persists without pane content, and its geometry on the workspace grid.
import type { CSSProperties } from "react";
import {
  isBoundedLayoutId,
  MAX_LAYOUT_CHILDREN,
  MAX_LAYOUT_DEPTH,
  MAX_LAYOUT_ITEMS,
} from "../persistenceLimits";

export type Direction = "row" | "column";
export type Edge = "top" | "bottom" | "left" | "right";
export type DropRegion = Edge | "center";

export type LayoutNode =
  | { type: "pane"; pane_id: string }
  | {
      type: "split";
      direction: Direction;
      children: LayoutNode[];
      /** Positive weights that sum to one, aligned with `children`. */
      weights: number[];
    };
type Split = Extract<LayoutNode, { type: "split" }>;

/** A complete layout as persisted. A null root holds no panes. */
export interface Layout {
  version: 1;
  root: LayoutNode | null;
}

export const EMPTY_LAYOUT: Layout = { version: 1, root: null };

const pane = (paneId: string): LayoutNode => ({
  type: "pane",
  pane_id: paneId,
});
const sum = (values: readonly number[]) => values.reduce((a, b) => a + b, 0);
const isRecord = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value);
const isPositive = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value) && value > 0;

/** Positive weights that sum to one. Missing or invalid entries count as 1. */
export function normalizeWeights(
  weights: readonly unknown[],
  count = weights.length,
): number[] {
  // Normalized weights pass through bit-identical, so normalizing again
  // cannot drift and defeat layout equality.
  if (
    weights.length === count &&
    weights.every(isPositive) &&
    Math.abs(sum(weights) - 1) <= 1e-12
  )
    return [...weights];
  const sanitized = Array.from({ length: count }, (_, index) => {
    const weight = weights[index];
    return isPositive(weight) ? weight : 1;
  });
  // Scale first so very large weights cannot overflow the sum.
  const maximum = Math.max(...sanitized);
  const scaled = sanitized.map((w) => Math.max(w / maximum, Number.MIN_VALUE));
  const total = sum(scaled);
  return scaled.map((w) => Math.max(w / total, Number.MIN_VALUE));
}

const nodePaneIds = (node: LayoutNode): string[] =>
  node.type === "pane" ? [node.pane_id] : node.children.flatMap(nodePaneIds);

/** In-order pane IDs in a layout. */
export const layoutPaneIds = (layout: Layout): string[] =>
  layout.root === null ? [] : nodePaneIds(layout.root);

export const hasPane = (layout: Layout, paneId: string): boolean =>
  layoutPaneIds(layout).includes(paneId);

/** Structural equality. Layouts are plain JSON built with one key order. */
export const sameLayout = (left: Layout, right: Layout): boolean =>
  left === right || JSON.stringify(left.root) === JSON.stringify(right.root);

/** `layout` with `root`, or `layout` itself when nothing changed. */
function withRoot(layout: Layout, root: LayoutNode | null): Layout {
  const next: Layout = { version: 1, root };
  return sameLayout(layout, next) ? layout : next;
}

/** A canonical split: a single child is promoted, and nested splits on the
 * same axis are flattened, keeping their relative proportions. */
function makeSplit(
  direction: Direction,
  children: readonly LayoutNode[],
  weights: readonly unknown[],
): LayoutNode | null {
  if (children.length <= 1) return children[0] ?? null;
  const shares = normalizeWeights(weights, children.length);
  const flat = children.flatMap((child, index): [LayoutNode, number][] =>
    child.type === "split" && child.direction === direction
      ? child.children.map((inner, i) => [
          inner,
          shares[index] * child.weights[i],
        ])
      : [[child, shares[index]]],
  );
  return {
    type: "split",
    direction,
    children: flat.map(([child]) => child),
    weights: normalizeWeights(flat.map(([, weight]) => weight)),
  };
}

/** Parse a serialized layout's root. Persisted layouts are untrusted:
 * invalid, unknown and duplicate leaves are dropped, and depth, breadth and
 * node count are bounded. */
function parseRoot(
  value: unknown,
  allowed: ReadonlySet<string> | null,
  seen = new Set<string>(),
): LayoutNode | null {
  const objects = new WeakSet<object>();
  let nodes = 0;
  const parse = (value: unknown, depth: number): LayoutNode | null => {
    if (
      !isRecord(value) ||
      depth > MAX_LAYOUT_DEPTH ||
      nodes >= MAX_LAYOUT_ITEMS ||
      objects.has(value)
    )
      return null;
    objects.add(value);
    nodes += 1;
    if (value.type === "pane") {
      const id = value.pane_id;
      if (!isBoundedLayoutId(id) || seen.has(id) || allowed?.has(id) === false)
        return null;
      seen.add(id);
      return pane(id);
    }
    if (
      value.type !== "split" ||
      (value.direction !== "row" && value.direction !== "column") ||
      !Array.isArray(value.children) ||
      value.children.length > MAX_LAYOUT_CHILDREN
    )
      return null;
    const weights =
      Array.isArray(value.weights) &&
      value.weights.length <= MAX_LAYOUT_CHILDREN
        ? value.weights
        : [];
    const kept = value.children.flatMap(
      (raw, index): [LayoutNode, unknown][] => {
        const child = parse(raw, depth + 1);
        return child === null ? [] : [[child, weights[index]]];
      },
    );
    if (kept.length <= 1) return kept[0]?.[0] ?? null;
    // Not `makeSplit`: a stored nested split on the same axis is a resizable
    // group of its own.
    return {
      type: "split",
      direction: value.direction,
      children: kept.map(([child]) => child),
      weights: normalizeWeights(kept.map(([, weight]) => weight)),
    };
  };
  return parse(isRecord(value) && value.version === 1 ? value.root : null, 1);
}

/** Parse a persisted layout. Which panes exist is reconciled later. */
export const parseLayout = (value: unknown): Layout => ({
  version: 1,
  root: parseRoot(value, null),
});

/** Reconcile a serialized layout with the visible panes: other leaves are
 * dropped, and missing panes are added in order after the first. */
export function reconcileLayout(
  value: unknown,
  visiblePaneIds: readonly string[],
): Layout {
  const allowed = new Set<string>();
  for (const paneId of visiblePaneIds) {
    if (allowed.size >= MAX_LAYOUT_ITEMS) break;
    if (isBoundedLayoutId(paneId)) allowed.add(paneId);
  }
  const [first, ...rest] = allowed;
  if (first === undefined) return EMPTY_LAYOUT;
  const seen = new Set<string>();
  let root = parseRoot(value, allowed, seen);
  if (root === null) root = pane(first);
  else if (!seen.has(first))
    root = makeSplit("row", [pane(first), root], [1, 1])!;
  // Each added pane goes right of the one added before it, keeping order.
  let anchor = first;
  for (const paneId of rest) {
    if (seen.has(paneId)) continue;
    root = moveToEdge(root, paneId, anchor, "right");
    anchor = paneId;
  }
  return { version: 1, root };
}

/** The child-index path to `paneId`'s leaf, or null when it is absent. */
function pathTo(node: LayoutNode, paneId: string): number[] | null {
  if (node.type === "pane") return node.pane_id === paneId ? [] : null;
  for (const [index, child] of node.children.entries()) {
    const path = pathTo(child, paneId);
    if (path !== null) return [index, ...path];
  }
  return null;
}

const nodeAt = (node: LayoutNode, path: readonly number[]): LayoutNode =>
  path.reduce((at, index) => (at as Split).children[index], node);

/** `node` with the subtree at `path` replaced by `update`'s result. Splits on
 * the way are rebuilt canonically, or as they were with `keepShape`. */
function updateAt(
  node: LayoutNode,
  path: readonly number[],
  update: (node: LayoutNode) => LayoutNode | null,
  keepShape = false,
): LayoutNode | null {
  if (path.length === 0) return update(node);
  const split = node as Split;
  const children = [...split.children] as (LayoutNode | null)[];
  children[path[0]] = updateAt(
    children[path[0]]!,
    path.slice(1),
    update,
    keepShape,
  );
  if (keepShape) return { ...split, children: children as LayoutNode[] };
  return makeSplit(
    split.direction,
    children.filter((child) => child !== null),
    split.weights.filter((_, index) => children[index] !== null),
  );
}

function removeNode(root: LayoutNode, paneId: string): LayoutNode | null {
  const path = pathTo(root, paneId);
  return path === null ? root : updateAt(root, path, () => null);
}

const edgeDirection = (edge: Edge): Direction =>
  edge === "left" || edge === "right" ? "row" : "column";
const isBefore = (edge: Edge) => edge === "left" || edge === "top";

/** Move or insert a pane at an edge of another. A sibling on that axis keeps
 * its share; otherwise the target splits in two, which flattens into a
 * parent on the same axis. */
function moveToEdge(
  root: LayoutNode,
  paneId: string,
  targetId: string,
  edge: Edge,
): LayoutNode {
  const targetPath = pathTo(root, targetId);
  if (paneId === targetId || targetPath === null) return root;
  const direction = edgeDirection(edge);
  const after = isBefore(edge) ? 0 : 1;
  const parentPath = targetPath.slice(0, -1);
  const parent = nodeAt(root, parentPath);
  const sourcePath = pathTo(root, paneId);
  if (
    parent.type === "split" &&
    parent.direction === direction &&
    sourcePath?.slice(0, -1).join() === parentPath.join()
  ) {
    const source = sourcePath[sourcePath.length - 1];
    const order = parent.children.map((_, i) => i).filter((i) => i !== source);
    order.splice(
      order.indexOf(targetPath[parentPath.length]) + after,
      0,
      source,
    );
    const reordered = {
      ...parent,
      children: order.map((i) => parent.children[i]),
      weights: order.map((i) => parent.weights[i]),
    };
    return updateAt(root, parentPath, () => reordered, true)!;
  }
  // The target is another pane, so it survives the detach.
  const detached = removeNode(root, paneId)!;
  const leaf = pane(paneId);
  return updateAt(detached, pathTo(detached, targetId)!, (target) =>
    makeSplit(direction, after ? [target, leaf] : [leaf, target], [1, 1]),
  )!;
}

export const removePane = (layout: Layout, paneId: string): Layout =>
  layout.root === null
    ? layout
    : withRoot(layout, removeNode(layout.root, paneId));

/** Place a pane not yet in the layout at an edge of `relativeTo`, or of the
 * last pane when that one is absent; alone in an empty layout. */
export function placePane(
  layout: Layout,
  paneId: string,
  relativeTo: string | null,
  edge: Edge,
): Layout {
  if (layout.root === null) return { version: 1, root: pane(paneId) };
  const paneIds = layoutPaneIds(layout);
  const target =
    relativeTo !== null && paneIds.includes(relativeTo)
      ? relativeTo
      : paneIds[paneIds.length - 1];
  return withRoot(layout, moveToEdge(layout.root, paneId, target, edge));
}

/** Apply a pane's drop on another: center swaps the two panes, an edge moves
 * the source beside the target. */
export function dropPane(
  layout: Layout,
  paneId: string,
  targetId: string,
  region: DropRegion,
): Layout {
  const root = layout.root;
  if (root === null) return layout;
  if (region !== "center")
    return withRoot(layout, moveToEdge(root, paneId, targetId, region));
  if (
    paneId === targetId ||
    !hasPane(layout, paneId) ||
    !hasPane(layout, targetId)
  )
    return layout;
  const swap = (node: LayoutNode): LayoutNode =>
    node.type === "split"
      ? { ...node, children: node.children.map(swap) }
      : node.pane_id === paneId
        ? pane(targetId)
        : node.pane_id === targetId
          ? pane(paneId)
          : node;
  return withRoot(layout, swap(root));
}

/** Share the named panes' combined weight equally wherever two or more of
 * them are leaves of one split. Other panes keep their exact shares. */
export function equalizePanes(
  layout: Layout,
  paneIds: readonly string[],
): Layout {
  if (paneIds.length < 2 || layout.root === null) return layout;
  const group = new Set(paneIds);
  const equalize = (node: LayoutNode): LayoutNode => {
    if (node.type === "pane") return node;
    const members = node.children.flatMap((child, index) =>
      child.type === "pane" && group.has(child.pane_id) ? [index] : [],
    );
    const weights = [...node.weights];
    if (members.length >= 2) {
      const share =
        sum(members.map((index) => weights[index])) / members.length;
      for (const index of members) weights[index] = share;
    }
    return { ...node, children: node.children.map(equalize), weights };
  };
  return withRoot(layout, equalize(layout.root));
}

/** LCM(2..6): splitting either full axis into 2-6 equal panes lands exactly
 * on integer grid lines, regardless of the workspace's aspect ratio. The
 * control panel's width steps by the same fraction of the canvas. */
export const GRID_DIVISIONS = 60;
const MIN_SPAN: Record<Direction, number> = { row: 4, column: 3 };
const DROP_EDGE_FRACTION = 0.25;

export interface Size {
  width: number;
  height: number;
}

export interface GridRect extends Size {
  x: number;
  y: number;
}

export interface GridSpec {
  columns: number;
  rows: number;
  cellWidth: number;
  cellHeight: number;
}

/** The grid line between two children of a split, in whole grid cells. */
export interface Divider {
  key: string;
  /** The split's child-index path from the root. */
  path: readonly number[];
  index: number;
  direction: Direction;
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

export interface Geometry {
  panes: Record<string, GridRect>;
  dividers: Divider[];
}

const clamp = (value: number, minimum: number, maximum: number) =>
  Math.min(maximum, Math.max(minimum, value));

function minimumSpan(node: LayoutNode, axis: Direction): number {
  if (node.type === "pane") return MIN_SPAN[axis];
  const spans = node.children.map((child) => minimumSpan(child, axis));
  return node.direction === axis ? sum(spans) : Math.max(...spans);
}

/** Fit a 60 x 60 grid to the workspace; dense layouts grow an axis in
 * multiples of 60 so every subtree gets its minimum span. */
export function gridFor(layout: Layout, workspace: Size): GridSpec {
  const lines = (axis: Direction) =>
    Math.max(
      1,
      Math.ceil(
        (layout.root ? minimumSpan(layout.root, axis) : 0) / GRID_DIVISIONS,
      ),
    ) * GRID_DIVISIONS;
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
function allocateSpans(
  total: number,
  weights: readonly number[],
  minimums: readonly number[],
): number[] {
  const spans: number[] = [];
  let consumed = 0;
  let remainingMinimum = sum(minimums);
  let cumulativeWeight = 0;
  for (let index = 0; index < minimums.length - 1; index++) {
    remainingMinimum -= minimums[index];
    cumulativeWeight += weights[index];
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

/** Resolve weights to integer grid lines: pane rectangles and dividers. */
export function layoutGeometry(
  root: LayoutNode | null,
  columns: number,
  rows: number,
): Geometry {
  const panes = Object.create(null) as Record<string, GridRect>;
  const dividers: Divider[] = [];
  const visit = (node: LayoutNode, rect: GridRect, path: number[]): void => {
    if (node.type === "pane") {
      panes[node.pane_id] = rect;
      return;
    }
    const row = node.direction === "row";
    const minimums = node.children.map((child) =>
      minimumSpan(child, node.direction),
    );
    const spans = allocateSpans(
      row ? rect.width : rect.height,
      normalizeWeights(node.weights, minimums.length),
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
      const next = node.children[index + 1];
      if (next === undefined) return;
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
        beforePaneId: nodePaneIds(child)[0],
        afterPaneId: nodePaneIds(next)[0],
      });
    });
  };
  if (root !== null)
    visit(root, { x: 0, y: 0, width: columns, height: rows }, []);
  return { panes, dividers };
}

/** The pane other than `sourcePaneId` under a grid point, and where on it a
 * drop lands: the nearest edge within a quarter of its size, else its center. */
export function dropTarget(
  panes: Record<string, GridRect>,
  sourcePaneId: string,
  x: number,
  y: number,
): { paneId: string; region: DropRegion } | null {
  for (const [paneId, rect] of Object.entries(panes)) {
    if (
      paneId === sourcePaneId ||
      x < rect.x ||
      x >= rect.x + rect.width ||
      y < rect.y ||
      y >= rect.y + rect.height
    )
      continue;
    const relativeX = (x - rect.x) / rect.width;
    const relativeY = (y - rect.y) / rect.height;
    const edges: [Edge, number][] = [
      ["left", relativeX],
      ["right", 1 - relativeX],
      ["top", relativeY],
      ["bottom", 1 - relativeY],
    ];
    const [edge, distance] = edges.reduce((nearest, entry) =>
      entry[1] < nearest[1] ? entry : nearest,
    );
    return { paneId, region: distance < DROP_EDGE_FRACTION ? edge : "center" };
  }
  return null;
}

/** The nearest pane center on the `edge` side of the source's center. */
export function paneToward(
  panes: Record<string, GridRect>,
  sourcePaneId: string,
  edge: Edge,
): string | null {
  const source = panes[sourcePaneId];
  if (source === undefined) return null;
  const horizontal = edgeDirection(edge) === "row";
  const sign = isBefore(edge) ? -1 : 1;
  const candidates = Object.entries(panes).flatMap(([paneId, rect]) => {
    const deltaX = rect.x + rect.width / 2 - (source.x + source.width / 2);
    const deltaY = rect.y + rect.height / 2 - (source.y + source.height / 2);
    const primary = (horizontal ? deltaX : deltaY) * sign;
    if (paneId === sourcePaneId || primary <= 0) return [];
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

/** Move a divider to an integer grid line within its bounds. */
export function resizeAt(
  layout: Layout,
  divider: Divider,
  requestedLine: number,
): { layout: Layout; gridLine: number } {
  const gridLine = clamp(requestedLine, divider.minimum, divider.maximum);
  if (gridLine === divider.coordinate) return { layout, gridLine };
  const spans = [...divider.spans];
  spans[divider.index] += gridLine - divider.coordinate;
  spans[divider.index + 1] -= gridLine - divider.coordinate;
  const root = updateAt(
    layout.root!,
    divider.path,
    (node) => ({ ...(node as Split), weights: normalizeWeights(spans) }),
    true,
  );
  return { layout: { version: 1, root }, gridLine };
}

/** The shares of their split, in whole percent, of the two children either
 * side of `divider` with it at grid line `line`. */
export function dividerShares(
  divider: Divider,
  line = divider.coordinate,
): [number, number] {
  const { nodeRect, spans, index } = divider;
  const total = divider.direction === "row" ? nodeRect.width : nodeRect.height;
  const before = spans[index] + line - divider.coordinate;
  const percent = (span: number) => Math.round((100 * span) / total);
  return [percent(before), percent(spans[index] + spans[index + 1] - before)];
}

// A grid line runs down the middle of each `--leika-pane-gap`: the workspace
// pads the canvas by half a gap and each card sits half a gap inside its slot,
// so equal splits make equal cards.
export const WORKSPACE_PADDING = "calc(var(--leika-pane-gap) / 2)";
const HALF_GAP = "var(--leika-pane-gap) / 2";
/** A divider is at least this thick to grab, even where the gap is narrower:
 * 8px, or more on a touch screen (`--leika-divider-hit`, which the divider
 * sets for coarse pointers). */
const DIVIDER_HIT = "max(var(--leika-pane-gap), var(--leika-divider-hit, 8px))";

/** Where a grid line falls on screen: a whole pixel, so no edge blurs and two
 * panes sharing a line stay exactly one gap apart. */
const linePx = (line: number, cellSize: number) => Math.round(line * cellSize);

/** A grid slot's whole-pixel box within the canvas, sized from its far edge
 * so rounding cannot change the gap to its neighbors. */
export function slotPx(rect: GridRect, { cellWidth, cellHeight }: GridSpec) {
  const left = linePx(rect.x, cellWidth);
  const top = linePx(rect.y, cellHeight);
  return {
    left,
    top,
    width: linePx(rect.x + rect.width, cellWidth) - left,
    height: linePx(rect.y + rect.height, cellHeight) - top,
  };
}

/** A grid slot's card: the slot inset by half a gap on every side, hidden
 * until the grid has a size and otherwise as visible as its page. */
export function cardStyle(rect: GridRect, grid: GridSpec): CSSProperties {
  const { left, top, width, height } = slotPx(rect, grid);
  return {
    position: "absolute",
    left: `calc(${left}px + ${HALF_GAP})`,
    top: `calc(${top}px + ${HALF_GAP})`,
    width: `calc(${width}px - var(--leika-pane-gap))`,
    height: `calc(${height}px - var(--leika-pane-gap))`,
    visibility:
      grid.cellWidth > 0 && grid.cellHeight > 0 ? undefined : "hidden",
  };
}

/** A divider's hit area: the gap strip centered on its grid line, running the
 * length of the cards on either side. */
export function dividerStyle(
  divider: Divider,
  { cellWidth, cellHeight }: GridSpec,
): CSSProperties {
  const vertical = divider.direction === "row";
  const { x, y, width, height } = divider.nodeRect;
  const [from, to] = vertical
    ? [linePx(y, cellHeight), linePx(y + height, cellHeight)]
    : [linePx(x, cellWidth), linePx(x + width, cellWidth)];
  const line = linePx(divider.coordinate, vertical ? cellWidth : cellHeight);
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
