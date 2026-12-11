import { describe, expect, it } from "vitest";

import {
  EMPTY_VIEWPORT_LAYOUT,
  ViewportLayout,
  ViewportLayoutNode,
  ViewportSplitDirection,
  collectViewportPaneIds,
  dropViewportPane,
  equalizeViewportPanes,
  normalizeViewportLayout,
  normalizeViewportWeights,
  placeViewportPane,
  reconcileViewportLayout,
  removeViewportPane,
} from "./layoutModel";
import {
  MAX_LAYOUT_CHILDREN,
  MAX_LAYOUT_DEPTH,
  MAX_LAYOUT_ID_CODE_UNITS,
  MAX_LAYOUT_ITEMS,
} from "../persistenceLimits";

const pane = (pane_id: string): ViewportLayoutNode => ({
  type: "pane",
  pane_id,
});
const split = (
  direction: ViewportSplitDirection,
  children: ViewportLayoutNode[],
  weights = children.map(() => 1 / children.length),
): ViewportLayoutNode => ({ type: "split", direction, children, weights });
const layout = (root: ViewportLayoutNode | null): ViewportLayout => ({
  version: 1,
  root,
});
const ids = collectViewportPaneIds;
/** An ordinary pane the structural tests arrange others around. */
const BASE = "base";

function expectValidLayout(value: ViewportLayout): void {
  const seen = new Set<string>();
  const visit = (node: ViewportLayoutNode): void => {
    if (node.type === "pane") {
      expect(seen.has(node.pane_id)).toBe(false);
      seen.add(node.pane_id);
      return;
    }
    expect(node.children.length).toBeGreaterThanOrEqual(2);
    expect(node.weights).toHaveLength(node.children.length);
    expect(node.weights.every((weight) => weight > 0)).toBe(true);
    expect(node.weights.reduce((sum, weight) => sum + weight, 0)).toBeCloseTo(
      1,
    );
    node.children.forEach(visit);
  };
  if (value.root !== null) visit(value.root);
}

it("normalizes weights to positive shares, even at extremes, and is idempotent", () => {
  expect(normalizeViewportWeights([2, -1, 2])).toEqual([0.4, 0.2, 0.4]);
  expect(normalizeViewportWeights([], 2)).toEqual([0.5, 0.5]);
  expect(normalizeViewportWeights([1e308, 1e308])).toEqual([0.5, 0.5]);
  const extreme = normalizeViewportWeights([1e308, Number.MIN_VALUE]);
  expect(extreme.every((weight) => Number.isFinite(weight) && weight > 0)).toBe(
    true,
  );
  expect(extreme[0] + extreme[1]).toBeCloseTo(1);
  expect(normalizeViewportWeights(extreme)).toEqual(extreme);
});

describe("parsing stored layouts", () => {
  it("keeps a stored layout and reads anything else as empty", () => {
    expect(
      normalizeViewportLayout({ version: 1, root: pane("image") }),
    ).toEqual(layout(pane("image")));
    expect(normalizeViewportLayout({ version: 1, root: null })).toEqual(
      EMPTY_VIEWPORT_LAYOUT,
    );
    expect(normalizeViewportLayout("invalid")).toEqual(EMPTY_VIEWPORT_LAYOUT);
  });

  it("drops deep, broad, cyclic and oversized input", () => {
    let deep: unknown = { type: "pane", pane_id: "last" };
    for (let depth = 0; depth <= MAX_LAYOUT_DEPTH; depth += 1)
      deep = { type: "split", direction: "row", children: [deep] };
    const broad = {
      type: "split",
      direction: "row",
      children: Array.from({ length: MAX_LAYOUT_CHILDREN + 1 }, (_, index) =>
        pane(`pane-${index}`),
      ),
    };
    const cyclic = {
      type: "split",
      direction: "row",
      children: [] as unknown[],
    };
    cyclic.children.push(cyclic);
    const oversized = pane("x".repeat(MAX_LAYOUT_ID_CODE_UNITS + 1));
    for (const root of [deep, broad, cyclic, oversized])
      expect(ids(normalizeViewportLayout({ version: 1, root }))).toEqual([]);
  });

  it("keeps the valid parts of a cyclic graph", () => {
    const cyclic = {
      type: "split",
      direction: "column",
      children: [] as unknown[],
      weights: [1, 1],
    };
    cyclic.children.push(cyclic, pane(BASE));
    const output = reconcileViewportLayout({ version: 1, root: cyclic }, [
      BASE,
      "image",
    ]);
    expect(ids(output)).toEqual([BASE, "image"]);
    expectValidLayout(output);
  });
});

describe("reconcileViewportLayout", () => {
  it("prunes unknown and duplicate panes, repairs weights, and appends missing panes", () => {
    const input = {
      version: 1,
      root: split(
        "row",
        [
          pane("unknown"),
          pane("image"),
          pane("image"),
          split("column", [{ type: "invalid" } as never, pane(BASE)], [-1, 2]),
        ],
        [9, 2, 3, 4],
      ),
    };
    const before = JSON.stringify(input);
    const output = reconcileViewportLayout(input, [BASE, "image", "plot"]);
    expect(ids(output)).toEqual(["image", BASE, "plot"]);
    expect(output.root).toMatchObject({ weights: [1 / 3, 1 / 3, 1 / 3] });
    expect(JSON.stringify(input)).toBe(before);
    expectValidLayout(output);
  });

  it("lays out missing panes in order, ignoring other versions", () => {
    expect(ids(reconcileViewportLayout(null, ["b", "a", "b"]))).toEqual([
      "b",
      "a",
    ]);
    expect(
      ids(reconcileViewportLayout({ version: 2, root: pane("a") }, ["a"])),
    ).toEqual(["a"]);
  });

  it("bounds a hostile pane list", () => {
    const paneIds = Array.from(
      { length: MAX_LAYOUT_ITEMS + 100 },
      (_, index) => `pane-${index}`,
    );
    const output = reconcileViewportLayout(null, [
      ...paneIds,
      ...paneIds,
      "x".repeat(MAX_LAYOUT_ID_CODE_UNITS + 1),
    ]);
    expect(ids(output)).toHaveLength(MAX_LAYOUT_ITEMS);
  });

  it("drops hidden panes and empties the layout when none is visible", () => {
    const pair = layout(split("row", [pane("a"), pane("image")]));
    expect(ids(reconcileViewportLayout(pair, ["image"]))).toEqual(["image"]);
    expect(reconcileViewportLayout(pair, [])).toEqual(EMPTY_VIEWPORT_LAYOUT);
  });

  it("keeps a stored nested split on the same axis as its own group", () => {
    const nested = split(
      "row",
      [pane(BASE), split("row", [pane("a"), pane("b")], [0.75, 0.25])],
      [0.5, 0.5],
    );
    const output = reconcileViewportLayout(layout(nested), [BASE, "a", "b"]);
    expect(output.root).toEqual(nested);
  });
});

it("removes a pane, collapsing a split left with one child", () => {
  const input = layout(
    split(
      "row",
      [
        pane(BASE),
        split("column", [pane("a"), pane("b")], [0.7, 0.3]),
        pane("c"),
      ],
      [0.2, 0.5, 0.3],
    ),
  );
  const output = removeViewportPane(input, "b");
  expect(output.root).toEqual(
    split("row", [pane(BASE), pane("a"), pane("c")], [0.2, 0.5, 0.3]),
  );
  expect(removeViewportPane(input, "missing")).toBe(input);
  expect(removeViewportPane(EMPTY_VIEWPORT_LAYOUT, "a")).toBe(
    EMPTY_VIEWPORT_LAYOUT,
  );
  expect(removeViewportPane(layout(pane(BASE)), BASE)).toEqual(
    EMPTY_VIEWPORT_LAYOUT,
  );
});

describe("edge drops", () => {
  it("splits a target on the drop's axis", () => {
    const withImage = dropViewportPane(
      layout(pane(BASE)),
      "image",
      BASE,
      "right",
    );
    const output = dropViewportPane(withImage, "plot", "image", "bottom");
    expect(output.root).toEqual(
      split("row", [
        pane(BASE),
        split("column", [pane("image"), pane("plot")]),
      ]),
    );
  });

  it("halves the target's share for a new sibling on the split's axis", () => {
    const input = layout(split("row", [pane(BASE), pane("image")], [0.8, 0.2]));
    const output = dropViewportPane(input, "plot", "image", "right");
    expect(output.root).toEqual(
      split("row", [pane(BASE), pane("image"), pane("plot")], [0.8, 0.1, 0.1]),
    );
  });

  it("reorders siblings without changing their shares", () => {
    const input = layout(
      split("row", [pane(BASE), pane("a"), pane("b")], [0.6, 0.3, 0.1]),
    );
    expect(dropViewportPane(input, "b", "a", "left").root).toEqual(
      split("row", [pane(BASE), pane("b"), pane("a")], [0.6, 0.1, 0.3]),
    );
  });

  it("detaches, collapses and reinserts a pane moved across axes", () => {
    const input = layout(
      split(
        "row",
        [pane(BASE), split("column", [pane("a"), pane("b")], [0.7, 0.3])],
        [0.6, 0.4],
      ),
    );
    const output = dropViewportPane(input, "a", BASE, "right");
    expect(ids(output)).toEqual([BASE, "a", "b"]);
    if (output.root?.type !== "split") throw new Error("Expected a split");
    output.root.weights.forEach((weight, index) =>
      expect(weight).toBeCloseTo([0.3, 0.3, 0.4][index]),
    );
    expectValidLayout(output);
  });

  it("places a new pane beside its anchor, the last pane, or alone", () => {
    const first = placeViewportPane(
      EMPTY_VIEWPORT_LAYOUT,
      "a",
      "missing",
      "right",
    );
    expect(first).toEqual(layout(pane("a")));
    const second = placeViewportPane(first, "b", null, "bottom");
    expect(second.root).toEqual(split("column", [pane("a"), pane("b")]));
    expect(ids(placeViewportPane(second, "c", "a", "left"))).toEqual([
      "c",
      "a",
      "b",
    ]);
  });
});

describe("center drops", () => {
  it("swap two panes without changing the geometry", () => {
    const input = layout(
      split(
        "row",
        [pane(BASE), split("column", [pane("a"), pane("b")], [0.7, 0.3])],
        [0.6, 0.4],
      ),
    );
    expect(dropViewportPane(input, BASE, "b", "center").root).toEqual(
      split(
        "row",
        [pane("b"), split("column", [pane("a"), pane(BASE)], [0.7, 0.3])],
        [0.6, 0.4],
      ),
    );
  });

  it("change nothing for a missing or self pane", () => {
    const input = layout(split("row", [pane(BASE), pane("a")]));
    for (const region of ["center", "right"] as const) {
      expect(dropViewportPane(input, "a", "a", region)).toBe(input);
      expect(dropViewportPane(input, "a", "missing", region)).toBe(input);
    }
    expect(dropViewportPane(input, "missing", "a", "center")).toBe(input);
  });
});

describe("equalizeViewportPanes", () => {
  it("levels the members of one split without disturbing other panes", () => {
    // base keeps 1/2; the group's combined 1/2 splits into thirds.
    const input = layout(
      split(
        "row",
        [pane(BASE), pane("a"), pane("b"), pane("c")],
        [0.5, 0.25, 0.125, 0.125],
      ),
    );
    expect(equalizeViewportPanes(input, ["a", "b", "c"]).root).toMatchObject({
      weights: [0.5, 0.5 / 3, 0.5 / 3, 0.5 / 3],
    });
    // "a" lives in a different split; only b and c level with each other.
    const nested = layout(
      split(
        "row",
        [split("column", [pane(BASE), pane("a")]), pane("b"), pane("c")],
        [0.5, 0.375, 0.125],
      ),
    );
    expect(equalizeViewportPanes(nested, ["a", "b", "c"]).root).toEqual(
      split(
        "row",
        [split("column", [pane(BASE), pane("a")]), pane("b"), pane("c")],
        [0.5, 0.25, 0.25],
      ),
    );
  });

  it("returns the same layout when fewer than two members match", () => {
    const input = layout(split("row", [pane(BASE), pane("a")], [0.75, 0.25]));
    expect(equalizeViewportPanes(input, ["a"])).toBe(input);
    expect(equalizeViewportPanes(input, ["a", "missing"])).toBe(input);
  });
});
