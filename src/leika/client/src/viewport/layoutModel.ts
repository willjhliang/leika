/**
 * The workspace layout: a tree of splits whose leaves name panes by ID, so a
 * layout persists without any pane content.
 */

import {
  isBoundedLayoutId,
  MAX_LAYOUT_CHILDREN,
  MAX_LAYOUT_DEPTH,
  MAX_LAYOUT_ITEMS,
} from "../persistenceLimits";

export type ViewportSplitDirection = "row" | "column";

export interface ViewportLayoutPane {
  type: "pane";
  pane_id: string;
}

export interface ViewportLayoutSplit {
  type: "split";
  direction: ViewportSplitDirection;
  children: ViewportLayoutNode[];
  /** Positive weights that sum to one, aligned with `children`. */
  weights: number[];
}

export type ViewportLayoutNode = ViewportLayoutPane | ViewportLayoutSplit;

/** A complete layout as persisted. A null root holds no panes. */
export interface ViewportLayout {
  version: 1;
  root: ViewportLayoutNode | null;
}

export type ViewportDropRegion = "center" | "top" | "bottom" | "left" | "right";

type EdgeRegion = Exclude<ViewportDropRegion, "center">;

export type ViewportLayoutPath = readonly number[];

const isRecord = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value);

const isPositiveFinite = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value) && value > 0;

/** Positive weights that sum to one. Missing or invalid entries count as 1. */
export function normalizeViewportWeights(
  weights: readonly unknown[],
  childCount = weights.length,
): number[] {
  // Normalized weights pass through bit-identical, so normalizing again
  // cannot drift and defeat layout equality.
  if (
    weights.length === childCount &&
    weights.every(isPositiveFinite) &&
    Math.abs(weights.reduce((sum, weight) => sum + weight, 0) - 1) <= 1e-12
  ) {
    return [...weights];
  }
  const sanitized = Array.from({ length: childCount }, (_, index) => {
    const weight = weights[index];
    return isPositiveFinite(weight) ? weight : 1;
  });
  // Scale first so very large weights cannot overflow the sum.
  const maximum = Math.max(...sanitized);
  const scaled = sanitized.map((weight) =>
    Math.max(weight / maximum, Number.MIN_VALUE),
  );
  const total = scaled.reduce((sum, weight) => sum + weight, 0);
  return scaled.map((weight) => Math.max(weight / total, Number.MIN_VALUE));
}

function collectPaneIds(node: ViewportLayoutNode): string[] {
  if (node.type === "pane") return [node.pane_id];
  return node.children.flatMap(collectPaneIds);
}

/** In-order pane IDs in a layout. */
export function collectViewportPaneIds(layout: ViewportLayout): string[] {
  return layout.root === null ? [] : collectPaneIds(layout.root);
}

function hasPane(node: ViewportLayoutNode, paneId: string): boolean {
  if (node.type === "pane") return node.pane_id === paneId;
  return node.children.some((child) => hasPane(child, paneId));
}

export function hasViewportPane(
  layout: ViewportLayout,
  paneId: string,
): boolean {
  return layout.root !== null && hasPane(layout.root, paneId);
}

function pane(paneId: string): ViewportLayoutPane {
  return { type: "pane", pane_id: paneId };
}

/** `layout` with `root`, or `layout` itself when the root is unchanged. */
function withRoot(
  layout: ViewportLayout,
  root: ViewportLayoutNode | null,
): ViewportLayout {
  return root === layout.root ? layout : { ...layout, root };
}

/**
 * Build a canonical split. A single child is promoted, and nested splits on
 * the same axis are flattened, keeping their relative proportions.
 */
function makeSplit(
  direction: ViewportSplitDirection,
  children: readonly ViewportLayoutNode[],
  weights: readonly unknown[],
): ViewportLayoutNode | null {
  if (children.length <= 1) return children[0] ?? null;

  const flattenedChildren: ViewportLayoutNode[] = [];
  const flattenedWeights: number[] = [];
  const parentWeights = normalizeViewportWeights(weights, children.length);
  children.forEach((child, index) => {
    if (child.type === "split" && child.direction === direction) {
      const childWeights = normalizeViewportWeights(
        child.weights,
        child.children.length,
      );
      child.children.forEach((grandchild, grandchildIndex) => {
        flattenedChildren.push(grandchild);
        flattenedWeights.push(
          parentWeights[index] * childWeights[grandchildIndex],
        );
      });
    } else {
      flattenedChildren.push(child);
      flattenedWeights.push(parentWeights[index]);
    }
  });
  return {
    type: "split",
    direction,
    children: flattenedChildren,
    weights: normalizeViewportWeights(flattenedWeights),
  };
}

interface ParseContext {
  readonly allowedPaneIds: ReadonlySet<string> | null;
  readonly seenPaneIds: Set<string>;
  readonly seenObjects: WeakSet<object>;
  visitedNodes: number;
}

/** Parse a serialized layout. Persisted layouts are untrusted: invalid,
 * unknown and duplicate leaves are dropped, and depth, breadth and node
 * count are bounded. */
function parseLayout(
  value: unknown,
  context: ParseContext,
  depth = 1,
): ViewportLayoutNode | null {
  if (
    !isRecord(value) ||
    depth > MAX_LAYOUT_DEPTH ||
    context.visitedNodes >= MAX_LAYOUT_ITEMS ||
    context.seenObjects.has(value)
  )
    return null;
  context.seenObjects.add(value);
  context.visitedNodes += 1;

  if (value.type === "pane") {
    const paneId = value.pane_id;
    if (
      !isBoundedLayoutId(paneId) ||
      (context.allowedPaneIds !== null &&
        !context.allowedPaneIds.has(paneId)) ||
      context.seenPaneIds.has(paneId)
    )
      return null;
    context.seenPaneIds.add(paneId);
    return pane(paneId);
  }

  if (
    value.type !== "split" ||
    (value.direction !== "row" && value.direction !== "column") ||
    !Array.isArray(value.children) ||
    value.children.length > MAX_LAYOUT_CHILDREN
  )
    return null;

  const rawWeights =
    Array.isArray(value.weights) && value.weights.length <= MAX_LAYOUT_CHILDREN
      ? value.weights
      : [];
  const children: ViewportLayoutNode[] = [];
  const weights: unknown[] = [];
  value.children.forEach((rawChild, index) => {
    const child = parseLayout(rawChild, context, depth + 1);
    if (child === null) return;
    children.push(child);
    weights.push(rawWeights[index]);
  });
  if (children.length <= 1) return children[0] ?? null;
  // Not `makeSplit`: a nested same-axis split saved by the viewer is a
  // resizable group of its own.
  return {
    type: "split",
    direction: value.direction,
    children,
    weights: normalizeViewportWeights(weights),
  };
}

function parseRoot(
  value: unknown,
  allowedPaneIds: ReadonlySet<string> | null,
  seenPaneIds = new Set<string>(),
): ViewportLayoutNode | null {
  const root = isRecord(value) && value.version === 1 ? value.root : undefined;
  return parseLayout(root, {
    allowedPaneIds,
    seenPaneIds,
    seenObjects: new WeakSet<object>(),
    visitedNodes: 0,
  });
}

/** Parse a persisted browser layout. Which panes exist is reconciled later,
 * once the server's snapshot arrives. */
export function normalizeViewportLayout(value: unknown): ViewportLayout {
  return { version: 1, root: parseRoot(value, null) };
}

/**
 * Reconcile any serialized layout with the panes visible in this browser:
 * other leaves are dropped, and missing panes are added beside the first
 * pane in `visiblePaneIds` order. With no visible panes the layout is empty.
 */
export function reconcileViewportLayout(
  value: unknown,
  visiblePaneIds: readonly string[],
): ViewportLayout {
  const allowedPaneIds = new Set<string>();
  for (const paneId of visiblePaneIds) {
    if (allowedPaneIds.size >= MAX_LAYOUT_ITEMS) break;
    if (isBoundedLayoutId(paneId)) allowedPaneIds.add(paneId);
  }
  const [firstPaneId, ...rest] = allowedPaneIds;
  if (firstPaneId === undefined) return { version: 1, root: null };
  const seenPaneIds = new Set<string>();
  let root = parseRoot(value, allowedPaneIds, seenPaneIds);
  if (root === null) root = pane(firstPaneId);
  else if (!seenPaneIds.has(firstPaneId))
    root = makeSplit("row", [pane(firstPaneId), root], [1, 1])!;
  // Each added pane goes right of the one added before it, keeping order.
  let anchorPaneId = firstPaneId;
  for (const paneId of rest) {
    if (seenPaneIds.has(paneId)) continue;
    root = insertPaneAtEdge(root, paneId, anchorPaneId, "right");
    anchorPaneId = paneId;
  }
  return { version: 1, root };
}

function sameLayoutNode(
  left: ViewportLayoutNode | null,
  right: ViewportLayoutNode | null,
): boolean {
  if (left === right) return true;
  if (left === null || right === null) return false;
  if (left.type === "pane" || right.type === "pane")
    return (
      left.type === "pane" &&
      right.type === "pane" &&
      left.pane_id === right.pane_id
    );
  return (
    left.direction === right.direction &&
    left.children.length === right.children.length &&
    left.weights.every((weight, index) => weight === right.weights[index]) &&
    left.children.every((child, index) =>
      sameLayoutNode(child, right.children[index]),
    )
  );
}

/** Structural equality for normalized layouts. */
export function sameViewportLayout(
  left: ViewportLayout,
  right: ViewportLayout,
): boolean {
  return left === right || sameLayoutNode(left.root, right.root);
}

/** `node` without `paneId`, collapsing splits left with one child; the same
 * node when `paneId` is absent. */
function removePane(
  node: ViewportLayoutNode,
  paneId: string,
): ViewportLayoutNode | null {
  if (node.type === "pane") return node.pane_id === paneId ? null : node;
  const remaining = node.children.map((child) => removePane(child, paneId));
  if (remaining.every((child, index) => child === node.children[index]))
    return node;
  const children: ViewportLayoutNode[] = [];
  const weights: number[] = [];
  remaining.forEach((child, index) => {
    if (child === null) return;
    children.push(child);
    weights.push(node.weights[index]);
  });
  return makeSplit(node.direction, children, weights);
}

export function removeViewportPane(
  layout: ViewportLayout,
  paneId: string,
): ViewportLayout {
  return layout.root === null
    ? layout
    : withRoot(layout, removePane(layout.root, paneId));
}

function regionDirection(region: EdgeRegion): ViewportSplitDirection {
  return region === "left" || region === "right" ? "row" : "column";
}

function regionIsBefore(region: EdgeRegion): boolean {
  return region === "left" || region === "top";
}

function childPaneIndex(split: ViewportLayoutSplit, paneId: string): number {
  return split.children.findIndex(
    (child) => child.type === "pane" && child.pane_id === paneId,
  );
}

/** Put `leaf` at the `region` edge of the target pane; the same node when
 * the target is absent. */
function insertAtTarget(
  node: ViewportLayoutNode,
  leaf: ViewportLayoutPane,
  targetPaneId: string,
  region: EdgeRegion,
): ViewportLayoutNode {
  const direction = regionDirection(region);
  const before = regionIsBefore(region);
  if (node.type === "pane") {
    if (node.pane_id !== targetPaneId) return node;
    return makeSplit(direction, before ? [leaf, node] : [node, leaf], [1, 1])!;
  }

  // Beside a child on the split's own axis, the new pane takes half the
  // target's share instead of nesting a split.
  const targetIndex = childPaneIndex(node, targetPaneId);
  if (node.direction === direction && targetIndex !== -1) {
    const children = [...node.children];
    const weights = [...node.weights];
    const half = weights[targetIndex] / 2;
    const insertIndex = targetIndex + (before ? 0 : 1);
    weights[targetIndex] = half;
    children.splice(insertIndex, 0, leaf);
    weights.splice(insertIndex, 0, half);
    return makeSplit(direction, children, weights)!;
  }

  for (const [index, child] of node.children.entries()) {
    const inserted = insertAtTarget(child, leaf, targetPaneId, region);
    if (inserted === child) continue;
    const children = [...node.children];
    children[index] = inserted;
    return makeSplit(node.direction, children, node.weights)!;
  }
  return node;
}

/** Move `paneId` to the `region` side of a sibling on that axis, keeping
 * every pane's share; the same node when the two are not such siblings. */
function reorderSiblingPane(
  node: ViewportLayoutNode,
  paneId: string,
  targetPaneId: string,
  region: EdgeRegion,
): ViewportLayoutNode {
  if (node.type === "pane") return node;
  const sourceIndex = childPaneIndex(node, paneId);
  const target = node.children[childPaneIndex(node, targetPaneId)];
  if (
    node.direction === regionDirection(region) &&
    sourceIndex !== -1 &&
    target !== undefined
  ) {
    const children = [...node.children];
    const weights = [...node.weights];
    const [source] = children.splice(sourceIndex, 1);
    const [sourceWeight] = weights.splice(sourceIndex, 1);
    const insertIndex =
      children.indexOf(target) + (regionIsBefore(region) ? 0 : 1);
    children.splice(insertIndex, 0, source);
    weights.splice(insertIndex, 0, sourceWeight);
    return { ...node, children, weights };
  }

  for (const [index, child] of node.children.entries()) {
    const reordered = reorderSiblingPane(child, paneId, targetPaneId, region);
    if (reordered === child) continue;
    const children = [...node.children];
    children[index] = reordered;
    return { ...node, children };
  }
  return node;
}

/**
 * Insert a new pane, or move one, to an edge of a target pane. Same-axis
 * siblings reorder without changing their sizes; other moves detach,
 * collapse and reinsert the pane. Absent or self targets change nothing.
 */
function insertPaneAtEdge(
  node: ViewportLayoutNode,
  paneId: string,
  targetPaneId: string,
  region: EdgeRegion,
): ViewportLayoutNode {
  if (paneId === targetPaneId || !hasPane(node, targetPaneId)) return node;
  if (hasPane(node, paneId)) {
    const reordered = reorderSiblingPane(node, paneId, targetPaneId, region);
    if (reordered !== node) return reordered;
  }
  // The target is another pane, so it survives the detach.
  const detached = removePane(node, paneId) ?? node;
  return insertAtTarget(detached, pane(paneId), targetPaneId, region);
}

/**
 * Place a pane that is not yet in the layout at an edge of `relativeTo`, or
 * of the last pane when that one is absent. In an empty layout the pane fills
 * the workspace.
 */
export function placeViewportPane(
  layout: ViewportLayout,
  paneId: string,
  relativeTo: string | null,
  region: EdgeRegion,
): ViewportLayout {
  if (layout.root === null) return { ...layout, root: pane(paneId) };
  const paneIds = collectPaneIds(layout.root);
  const target =
    relativeTo !== null && paneIds.includes(relativeTo)
      ? relativeTo
      : paneIds[paneIds.length - 1];
  return withRoot(
    layout,
    insertPaneAtEdge(layout.root, paneId, target, region),
  );
}

function swapPaneIds(
  node: ViewportLayoutNode,
  paneId: string,
  targetPaneId: string,
): ViewportLayoutNode {
  if (node.type === "pane") {
    if (node.pane_id === paneId) return pane(targetPaneId);
    if (node.pane_id === targetPaneId) return pane(paneId);
    return node;
  }
  const children = node.children.map((child) =>
    swapPaneIds(child, paneId, targetPaneId),
  );
  return children.every((child, index) => child === node.children[index])
    ? node
    : { ...node, children };
}

/**
 * Apply a pane-header drop. Center swaps the two panes' positions; an edge
 * moves the source pane beside the target.
 */
export function dropViewportPane(
  layout: ViewportLayout,
  paneId: string,
  targetPaneId: string,
  region: ViewportDropRegion,
): ViewportLayout {
  const root = layout.root;
  if (root === null) return layout;
  if (region !== "center")
    return withRoot(
      layout,
      insertPaneAtEdge(root, paneId, targetPaneId, region),
    );
  if (
    paneId === targetPaneId ||
    !hasPane(root, paneId) ||
    !hasPane(root, targetPaneId)
  )
    return layout;
  return withRoot(layout, swapPaneIds(root, paneId, targetPaneId));
}

/** Replace the weights of the split at `path`, a child-index path from the
 * root. */
export function setViewportSplitWeights(
  layout: ViewportLayout,
  path: ViewportLayoutPath,
  weights: readonly number[],
): ViewportLayout {
  const update = (
    node: ViewportLayoutNode,
    depth: number,
  ): ViewportLayoutNode => {
    if (node.type === "pane") return node;
    if (depth === path.length)
      return { ...node, weights: normalizeViewportWeights(weights) };
    const children = [...node.children];
    children[path[depth]] = update(children[path[depth]], depth + 1);
    return { ...node, children };
  };
  return layout.root === null
    ? layout
    : { ...layout, root: update(layout.root, 0) };
}

function equalizePanesInNode(
  node: ViewportLayoutNode,
  paneIds: ReadonlySet<string>,
): ViewportLayoutNode {
  if (node.type === "pane") return node;
  const children = node.children.map((child) =>
    equalizePanesInNode(child, paneIds),
  );
  const members = children.flatMap((child, index) =>
    child.type === "pane" && paneIds.has(child.pane_id) ? [index] : [],
  );
  const weights = [...node.weights];
  if (members.length >= 2) {
    const share =
      members.reduce((sum, index) => sum + weights[index], 0) / members.length;
    for (const index of members) weights[index] = share;
  }
  return children.every((child, index) => child === node.children[index]) &&
    weights.every((weight, index) => weight === node.weights[index])
    ? node
    : { ...node, children, weights };
}

/**
 * Share the named panes' combined weight equally wherever two or more of
 * them are leaves of one split. Other panes keep their exact shares.
 */
export function equalizeViewportPanes(
  layout: ViewportLayout,
  paneIds: readonly string[],
): ViewportLayout {
  if (paneIds.length < 2 || layout.root === null) return layout;
  return withRoot(layout, equalizePanesInNode(layout.root, new Set(paneIds)));
}
