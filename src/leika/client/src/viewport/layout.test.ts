import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import {
  type Direction,
  EMPTY_LAYOUT,
  type Layout,
  type LayoutNode,
  cardStyle,
  dividerShares,
  dividerStyle,
  dropPane,
  dropTarget,
  equalizePanes,
  gridFor,
  layoutGeometry,
  layoutPaneIds as ids,
  normalizeWeights,
  paneToward,
  parseLayout,
  placePane,
  reconcileLayout,
  removePane,
  resizeAt,
  slotPx,
} from "./layout";
import { ViewportDivider } from "./ViewportDivider";
import {
  MAX_LAYOUT_CHILDREN,
  MAX_LAYOUT_DEPTH,
  MAX_LAYOUT_ID_CODE_UNITS,
  MAX_LAYOUT_ITEMS,
} from "../persistenceLimits";

const pane = (pane_id: string): LayoutNode => ({ type: "pane", pane_id });
const split = (
  direction: Direction,
  children: LayoutNode[],
  weights = children.map(() => 1 / children.length),
): LayoutNode => ({ type: "split", direction, children, weights });
const layout = (root: LayoutNode | null): Layout => ({ version: 1, root });
/** An ordinary pane the structural tests arrange others around. */
const BASE = "base";

/** Canonical layouts parse unchanged: unique leaves, splits of two or more
 * children, and normalized weights. */
const expectValidLayout = (value: Layout) =>
  expect(parseLayout(value)).toEqual(value);

it("normalizes weights to positive shares, even at extremes, and is idempotent", () => {
  expect(normalizeWeights([2, -1, 2])).toEqual([0.4, 0.2, 0.4]);
  expect(normalizeWeights([], 2)).toEqual([0.5, 0.5]);
  expect(normalizeWeights([1e308, 1e308])).toEqual([0.5, 0.5]);
  const extreme = normalizeWeights([1e308, Number.MIN_VALUE]);
  expect(extreme.every((weight) => Number.isFinite(weight) && weight > 0)).toBe(
    true,
  );
  expect(extreme[0] + extreme[1]).toBeCloseTo(1);
  expect(normalizeWeights(extreme)).toEqual(extreme);
});

describe("stored layouts", () => {
  it("keeps a stored layout and reads anything else as empty", () => {
    expect(parseLayout(layout(pane("image")))).toEqual(layout(pane("image")));
    expect(parseLayout(layout(null))).toEqual(EMPTY_LAYOUT);
    expect(parseLayout("invalid")).toEqual(EMPTY_LAYOUT);
    expect(
      ids(reconcileLayout({ version: 2, root: pane("a") }, ["a"])),
    ).toEqual(["a"]);
  });

  it("drops deep, broad, cyclic and oversized input, keeping valid parts", () => {
    let deep: unknown = pane("last");
    for (let depth = 0; depth <= MAX_LAYOUT_DEPTH; depth += 1)
      deep = { type: "split", direction: "row", children: [deep] };
    const broad = split(
      "row",
      Array.from({ length: MAX_LAYOUT_CHILDREN + 1 }, (_, i) => pane(`p${i}`)),
    );
    const cyclic = { ...split("row", []), children: [] as unknown[] };
    cyclic.children.push(cyclic);
    const oversized = pane("x".repeat(MAX_LAYOUT_ID_CODE_UNITS + 1));
    for (const root of [deep, broad, cyclic, oversized])
      expect(ids(parseLayout({ version: 1, root }))).toEqual([]);

    cyclic.children.push(pane(BASE));
    const output = reconcileLayout(layout(cyclic as never), [BASE, "image"]);
    expect(ids(output)).toEqual([BASE, "image"]);
    expectValidLayout(output);
  });

  it("bounds a hostile pane list", () => {
    const paneIds = Array.from(
      { length: MAX_LAYOUT_ITEMS + 100 },
      (_, index) => `pane-${index}`,
    );
    const output = reconcileLayout(null, [
      ...paneIds,
      ...paneIds,
      "x".repeat(MAX_LAYOUT_ID_CODE_UNITS + 1),
    ]);
    expect(ids(output)).toHaveLength(MAX_LAYOUT_ITEMS);
  });
});

describe("reconcileLayout", () => {
  it("prunes unknown and duplicate panes, repairs weights, and appends missing panes in order", () => {
    const input = layout(
      split(
        "row",
        [
          pane("unknown"),
          pane("image"),
          pane("image"),
          split("column", [{ type: "invalid" } as never, pane(BASE)], [-1, 2]),
        ],
        [9, 2, 3, 4],
      ),
    );
    const before = JSON.stringify(input);
    const output = reconcileLayout(input, [BASE, "image", "plot"]);
    expect(ids(output)).toEqual(["image", BASE, "plot"]);
    expect(output.root).toMatchObject({ weights: [1 / 3, 1 / 3, 1 / 3] });
    expect(JSON.stringify(input)).toBe(before);
    expectValidLayout(output);
    expect(ids(reconcileLayout(null, ["b", "a", "b"]))).toEqual(["b", "a"]);
  });

  it("drops hidden panes and empties the layout when none is visible", () => {
    const pair = layout(split("row", [pane("a"), pane("image")]));
    expect(ids(reconcileLayout(pair, ["image"]))).toEqual(["image"]);
    expect(reconcileLayout(pair, [])).toEqual(EMPTY_LAYOUT);
  });

  it("keeps a stored nested split on the same axis as its own group", () => {
    const nested = split(
      "row",
      [pane(BASE), split("row", [pane("a"), pane("b")], [0.75, 0.25])],
      [0.5, 0.5],
    );
    const output = reconcileLayout(layout(nested), [BASE, "a", "b"]);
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
  expect(removePane(input, "b").root).toEqual(
    split("row", [pane(BASE), pane("a"), pane("c")], [0.2, 0.5, 0.3]),
  );
  expect(removePane(input, "missing")).toBe(input);
  expect(removePane(EMPTY_LAYOUT, "a")).toBe(EMPTY_LAYOUT);
  expect(removePane(layout(pane(BASE)), BASE)).toEqual(EMPTY_LAYOUT);
});

describe("pane drops", () => {
  const crossed = layout(
    split(
      "row",
      [pane(BASE), split("column", [pane("a"), pane("b")], [0.7, 0.3])],
      [0.6, 0.4],
    ),
  );

  it.each([
    {
      name: "splits a target on the drop's axis",
      input: split("row", [pane(BASE), pane("image")]),
      drop: ["plot", "image", "bottom"],
      root: split("row", [
        pane(BASE),
        split("column", [pane("image"), pane("plot")]),
      ]),
    },
    {
      name: "halves the target's share for a new sibling on the split's axis",
      input: split("row", [pane(BASE), pane("image")], [0.8, 0.2]),
      drop: ["plot", "image", "right"],
      root: split(
        "row",
        [pane(BASE), pane("image"), pane("plot")],
        [0.8, 0.1, 0.1],
      ),
    },
    {
      name: "reorders siblings without changing their shares",
      input: split("row", [pane(BASE), pane("a"), pane("b")], [0.6, 0.3, 0.1]),
      drop: ["b", "a", "left"],
      root: split("row", [pane(BASE), pane("b"), pane("a")], [0.6, 0.1, 0.3]),
    },
    {
      name: "swaps two panes at the center without changing the geometry",
      input: crossed.root!,
      drop: [BASE, "b", "center"],
      root: split(
        "row",
        [pane("b"), split("column", [pane("a"), pane(BASE)], [0.7, 0.3])],
        [0.6, 0.4],
      ),
    },
  ] as const)("$name", ({ input, drop: [paneId, target, region], root }) => {
    expect(dropPane(layout(input), paneId, target, region).root).toEqual(root);
  });

  it("detaches, collapses and reinserts a pane moved across axes", () => {
    const output = dropPane(crossed, "a", BASE, "right");
    expect(ids(output)).toEqual([BASE, "a", "b"]);
    if (output.root?.type !== "split") throw new Error("Expected a split");
    output.root.weights.forEach((weight, index) =>
      expect(weight).toBeCloseTo([0.3, 0.3, 0.4][index]),
    );
    expectValidLayout(output);
  });

  it("changes nothing for a missing or self pane", () => {
    const input = layout(split("row", [pane(BASE), pane("a")]));
    for (const region of ["center", "right"] as const) {
      expect(dropPane(input, "a", "a", region)).toBe(input);
      expect(dropPane(input, "a", "missing", region)).toBe(input);
    }
    expect(dropPane(input, "missing", "a", "center")).toBe(input);
  });

  it("places a new pane beside its anchor, the last pane, or alone", () => {
    const first = placePane(EMPTY_LAYOUT, "a", "missing", "right");
    expect(first).toEqual(layout(pane("a")));
    const second = placePane(first, "b", null, "bottom");
    expect(second.root).toEqual(split("column", [pane("a"), pane("b")]));
    expect(ids(placePane(second, "c", "a", "left"))).toEqual(["c", "a", "b"]);
  });
});

it("equalizes a group's members within each split, leaving other panes", () => {
  // base keeps 1/2; the group's combined 1/2 splits into thirds.
  const flat = layout(
    split(
      "row",
      [pane(BASE), pane("a"), pane("b"), pane("c")],
      [0.5, 0.25, 0.125, 0.125],
    ),
  );
  expect(equalizePanes(flat, ["a", "b", "c"]).root).toMatchObject({
    weights: [0.5, 0.5 / 3, 0.5 / 3, 0.5 / 3],
  });
  // "a" lives in a different split; only b and c level with each other.
  const inner = split("column", [pane(BASE), pane("a")]);
  const nested = layout(
    split("row", [inner, pane("b"), pane("c")], [0.5, 0.375, 0.125]),
  );
  expect(equalizePanes(nested, ["a", "b", "c"]).root).toEqual(
    split("row", [inner, pane("b"), pane("c")], [0.5, 0.25, 0.25]),
  );
  const pair = layout(split("row", [pane(BASE), pane("a")], [0.75, 0.25]));
  expect(equalizePanes(pair, ["a"])).toBe(pair);
  expect(equalizePanes(pair, ["a", "missing"])).toBe(pair);
});

// primary | (video / plot)
const nested = layout(
  split("row", [
    pane("primary"),
    split("column", [pane("video"), pane("plot")]),
  ]),
);
const measure = (value: Layout, width: number, height: number) => {
  const grid = gridFor(value, { width, height });
  return { grid, ...layoutGeometry(value.root, grid.columns, grid.rows) };
};
const equalSplit = (direction: Direction, count: number) =>
  layout(
    split(
      direction,
      Array.from({ length: count }, (_, index) => pane(`pane-${index}`)),
    ),
  );

describe("grid geometry", () => {
  it.each([
    [960, 700],
    [1920, 10],
  ])("keeps exact halves in a %i x %i workspace", (width, height) => {
    const { grid, panes, dividers } = measure(nested, width, height);
    expect(grid).toEqual({
      columns: 60,
      rows: 60,
      cellWidth: width / 60,
      cellHeight: height / 60,
    });
    expect(panes.video).toEqual({ x: 30, y: 0, width: 30, height: 30 });
    expect(dividers.every((d) => Number.isInteger(d.coordinate))).toBe(true);
    expect(slotPx(panes.plot, grid)).toEqual({
      left: width / 2,
      top: height / 2,
      width: width / 2,
      height: height / 2,
    });
  });

  it.each(["row", "column"] as const)(
    "splits a full %s into three equal panes, and grows the grid to keep minimum sizes",
    (direction) => {
      const three = measure(equalSplit(direction, 3), 1920, 1080);
      const along = direction === "row" ? "width" : "height";
      expect(Object.values(three.panes).map((rect) => rect[along])).toEqual([
        20, 20, 20,
      ]);

      const dense = measure(equalSplit(direction, 21), 960, 700);
      expect([dense.grid.columns, dense.grid.rows]).toEqual(
        direction === "row" ? [120, 60] : [60, 120],
      );
      for (const rect of Object.values(dense.panes)) {
        expect(rect.width).toBeGreaterThanOrEqual(4);
        expect(rect.height).toBeGreaterThanOrEqual(3);
      }
      const last = slotPx(dense.panes["pane-20"], dense.grid);
      expect([last.left + last.width, last.top + last.height]).toEqual([
        960, 700,
      ]);
    },
  );

  it.each([
    [0, 700],
    [960, 0],
  ])("hides panes in an unmeasured %i x %i workspace", (width, height) => {
    const { grid } = measure(nested, width, height);
    expect([grid.cellWidth, grid.cellHeight]).toEqual([0, 0]);
    const whole = { x: 0, y: 0, width: 60, height: 60 };
    expect(cardStyle(whole, grid).visibility).toBe("hidden");
  });

  it("rounds shared pane edges to the same whole pixel on both axes", () => {
    const { grid, panes } = measure(nested, 961, 701);
    const [primary, video, plot] = ["primary", "video", "plot"].map((id) =>
      slotPx(panes[id], grid),
    );
    expect(primary.width).toBe(video.left);
    expect(video.left).toBe(plot.left);
    expect(video.height).toBe(plot.top);
    expect([plot.left + plot.width, plot.top + plot.height]).toEqual([
      961, 701,
    ]);
    for (const rect of [primary, video, plot])
      expect(Object.values(rect).every(Number.isInteger)).toBe(true);
  });

  it("insets each card by half the pane gap, and centers divider strips on their line", () => {
    const { grid, panes, dividers } = measure(nested, 960, 700);
    expect(cardStyle(panes.video, grid)).toMatchObject({
      left: "calc(480px + var(--leika-pane-gap) / 2)",
      top: "calc(0px + var(--leika-pane-gap) / 2)",
      width: "calc(480px - var(--leika-pane-gap))",
      height: "calc(350px - var(--leika-pane-gap))",
    });
    // The root divider's strip runs the length of the cards beside it.
    const root = dividers.find((divider) => divider.path.length === 0)!;
    expect(dividerStyle(root, grid)).toMatchObject({
      left: "calc(480px - max(var(--leika-pane-gap), var(--leika-divider-hit, 8px)) / 2)",
      top: "calc(0px + var(--leika-pane-gap) / 2)",
      width: "max(var(--leika-pane-gap), var(--leika-divider-hit, 8px))",
      height: "calc(700px - var(--leika-pane-gap))",
    });
  });

  it("moves a divider to a grid line within its split's minimum spans", () => {
    const { dividers } = measure(nested, 960, 576);
    const [root, inner] = [0, 1].map((depth) =>
      dividers.find((divider) => divider.path.length === depth)!,
    );
    expect(root).toMatchObject({ minimum: 4, maximum: 56 });
    const moved = resizeAt(nested, root, 20);
    expect(moved.gridLine).toBe(20);
    expect(moved.layout.root).toMatchObject({ weights: [20 / 60, 40 / 60] });
    expect(resizeAt(nested, root, -100).gridLine).toBe(4);
    expect(resizeAt(nested, root, 30).layout).toBe(nested);
    // A nested split is found by its path; its parent keeps its weights.
    expect(resizeAt(nested, inner, 15).layout.root).toEqual({
      ...nested.root,
      children: [
        pane("primary"),
        expect.objectContaining({ weights: [0.25, 0.75] }),
      ],
    });
  });

  it("gives a divider's two sides as whole percent of their split", () => {
    const { dividers } = measure(nested, 960, 576);
    const [root, inner] = [0, 1].map((depth) =>
      dividers.find((divider) => divider.path.length === depth)!,
    );
    expect(dividerShares(root)).toEqual([50, 50]);
    expect(dividerShares(root, 20)).toEqual([33, 67]);
    // A nested split's shares are of that split, not the workspace.
    expect(dividerShares(inner, 15)).toEqual([25, 75]);
  });

  it("finds the pane under a drop, other than the dragged one, and its region", () => {
    const panes = {
      dragged: { x: 0, y: 20, width: 10, height: 20 },
      target: { x: 10, y: 20, width: 40, height: 20 },
    };
    const at = (x: number, y: number) =>
      dropTarget(panes, "dragged", x, y)?.region ?? null;
    expect(
      [
        [11, 30],
        [49, 30],
        [30, 21],
        [30, 39],
        [30, 30],
        [5, 30],
        [50, 30],
      ].map(([x, y]) => at(x, y)),
    ).toEqual(["left", "right", "top", "bottom", "center", null, null]);
  });

  it("chooses deterministic directional keyboard targets", () => {
    const panes = {
      primary: { x: 0, y: 0, width: 20, height: 20 },
      upper: { x: 20, y: 0, width: 20, height: 10 },
      lower: { x: 20, y: 10, width: 20, height: 10 },
    };
    expect(paneToward(panes, "primary", "right")).toBe("lower");
    expect(paneToward(panes, "upper", "bottom")).toBe("lower");
    expect(paneToward(panes, "primary", "left")).toBeNull();
  });
});

describe("ViewportDivider", () => {
  const { grid, dividers } = measure(nested, 960, 700);
  const renderSeam = (depth: number) =>
    renderToStaticMarkup(
      React.createElement(ViewportDivider, {
        divider: dividers.find((divider) => divider.path.length === depth)!,
        grid,
        compact: true,
        geometryTransition: undefined,
        label: "Resize Before and After",
        valueText: "Before 50%, After 50%",
        handlers: { pointerDown: () => {}, keyDown: () => {} },
      }),
    );

  it("draws each compact seam once, as a hairline on its grid line", () => {
    expect(renderSeam(0)).toContain("left:50%;width:1px;top:0");
    // The inner seam starts a pixel past the root seam it meets.
    expect(renderSeam(1)).toContain("top:50%;height:1px;left:1px");
  });
});
