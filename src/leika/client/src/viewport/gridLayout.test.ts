import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { ViewportLayout, ViewportSplitDirection } from "./layoutModel";
import {
  computeLayoutGeometry,
  directionalPaneTarget,
  dividerStripStyle,
  dropRegionForPoint,
  gridSpecForLayout,
  panePositionStyle,
  paneSlotPx,
  resizeLayoutAtGridLine,
} from "./gridLayout";
import { ViewportDivider } from "./ViewportDivider";

// primary | (video / plot)
const nestedLayout: ViewportLayout = {
  version: 1,
  root: {
    type: "split",
    direction: "row",
    children: [
      { type: "pane", pane_id: "primary" },
      {
        type: "split",
        direction: "column",
        children: [
          { type: "pane", pane_id: "video" },
          { type: "pane", pane_id: "plot" },
        ],
        weights: [0.5, 0.5],
      },
    ],
    weights: [0.5, 0.5],
  },
};

function measure(layout: ViewportLayout, width: number, height: number) {
  const grid = gridSpecForLayout(layout, { width, height });
  return {
    grid,
    ...computeLayoutGeometry(layout.root, grid.columns, grid.rows),
  };
}

function equalSplit(
  direction: ViewportSplitDirection,
  count: number,
): ViewportLayout {
  return {
    version: 1,
    root: {
      type: "split",
      direction,
      children: Array.from({ length: count }, (_, index) => ({
        type: "pane" as const,
        pane_id: `pane-${index}`,
      })),
      weights: Array.from({ length: count }, () => 1 / count),
    },
  };
}

describe("grid geometry", () => {
  it.each([
    { width: 960, height: 700 },
    { width: 1920, height: 10 },
  ])("keeps exact halves in a $width x $height workspace", (workspace) => {
    const { grid, panes, dividers } = measure(
      nestedLayout,
      workspace.width,
      workspace.height,
    );
    expect(grid).toEqual({
      columns: 60,
      rows: 60,
      cellWidth: workspace.width / 60,
      cellHeight: workspace.height / 60,
    });
    expect(panes.video).toEqual({ x: 30, y: 0, width: 30, height: 30 });
    expect(
      dividers.every(({ coordinate }) => Number.isInteger(coordinate)),
    ).toBe(true);
    expect(paneSlotPx(panes.plot, grid)).toEqual({
      left: workspace.width / 2,
      top: workspace.height / 2,
      width: workspace.width / 2,
      height: workspace.height / 2,
    });
  });

  it.each(["row", "column"] as const)(
    "splits a full %s into three equal panes, and grows the grid to keep minimum sizes",
    (direction) => {
      const three = measure(equalSplit(direction, 3), 1920, 1080);
      expect(
        Object.values(three.panes).map((rect) =>
          direction === "row" ? rect.width : rect.height,
        ),
      ).toEqual([20, 20, 20]);

      const dense = measure(equalSplit(direction, 21), 960, 700);
      expect([dense.grid.columns, dense.grid.rows]).toEqual(
        direction === "row" ? [120, 60] : [60, 120],
      );
      for (const rect of Object.values(dense.panes)) {
        expect(rect.width).toBeGreaterThanOrEqual(4);
        expect(rect.height).toBeGreaterThanOrEqual(3);
      }
      const last = paneSlotPx(dense.panes["pane-20"], dense.grid);
      expect([last.left + last.width, last.top + last.height]).toEqual([
        960, 700,
      ]);
    },
  );

  it.each([
    { width: 0, height: 700 },
    { width: 960, height: 0 },
  ])("hides panes in an unmeasured workspace ($width x $height)", (size) => {
    const { grid } = measure(nestedLayout, size.width, size.height);
    expect([grid.cellWidth, grid.cellHeight]).toEqual([0, 0]);
    expect(
      panePositionStyle({ x: 0, y: 0, width: 60, height: 60 }, grid).visibility,
    ).toBe("hidden");
  });

  it("rounds shared pane edges to the same whole pixel on both axes", () => {
    const { grid, panes } = measure(nestedLayout, 961, 701);
    const primary = paneSlotPx(panes.primary, grid);
    const video = paneSlotPx(panes.video, grid);
    const plot = paneSlotPx(panes.plot, grid);
    expect(primary.width).toBe(video.left);
    expect(video.left).toBe(plot.left);
    expect(video.height).toBe(plot.top);
    expect([plot.left + plot.width, plot.top + plot.height]).toEqual([
      961, 701,
    ]);
    for (const rect of [primary, video, plot])
      expect(Object.values(rect).every(Number.isInteger)).toBe(true);
  });

  it("insets each card by half the pane gap, leaving a whole gap on each seam", () => {
    const { grid, panes, dividers } = measure(nestedLayout, 960, 700);
    expect(panePositionStyle(panes.video, grid)).toMatchObject({
      left: "calc(480px + var(--leika-pane-gap) / 2)",
      top: "calc(0px + var(--leika-pane-gap) / 2)",
      width: "calc(480px - var(--leika-pane-gap))",
      height: "calc(350px - var(--leika-pane-gap))",
    });
    // The root divider's strip is centred on its grid line and runs the
    // length of the cards beside it.
    const root = dividers.find((divider) => divider.path.length === 0)!;
    expect(dividerStripStyle(root, grid)).toMatchObject({
      left: "calc(480px - max(var(--leika-pane-gap), 8px) / 2)",
      top: "calc(0px + var(--leika-pane-gap) / 2)",
      width: "max(var(--leika-pane-gap), 8px)",
      height: "calc(700px - var(--leika-pane-gap))",
    });
  });

  it("moves a divider to a grid line within its split's minimum spans", () => {
    const { dividers } = measure(nestedLayout, 960, 576);
    const [root, inner] = [0, 1].map((depth) =>
      dividers.find((divider) => divider.path.length === depth)!,
    );
    expect(root).toMatchObject({ minimum: 4, maximum: 56 });

    const moved = resizeLayoutAtGridLine(nestedLayout, root, 20);
    expect(moved.gridLine).toBe(20);
    expect(moved.layout.root).toMatchObject({ weights: [20 / 60, 40 / 60] });
    expect(resizeLayoutAtGridLine(nestedLayout, root, -100).gridLine).toBe(4);
    // A nested split is found by its path; its parent keeps its weights.
    expect(resizeLayoutAtGridLine(nestedLayout, inner, 15).layout.root).toEqual(
      {
        ...nestedLayout.root,
        children: [
          { type: "pane", pane_id: "primary" },
          expect.objectContaining({ weights: [0.25, 0.75] }),
        ],
      },
    );
  });
});

describe("ViewportDivider", () => {
  const { grid, dividers } = measure(nestedLayout, 960, 700);
  const render = (depth: number, compact: boolean) =>
    renderToStaticMarkup(
      React.createElement(ViewportDivider, {
        divider: dividers.find((divider) => divider.path.length === depth)!,
        grid,
        compact,
        active: false,
        geometryTransition: undefined,
        beforeTitle: "Before",
        afterTitle: "After",
        onPointerDown: () => {},
        onKeyDown: () => {},
      }),
    );

  it("draws nothing at rest between comfortable cards", () => {
    const markup = render(0, false);
    expect(markup).toContain('role="separator"');
    expect(markup).toContain("opacity-0");
    expect(markup).not.toContain("--leika-hairline");
  });

  it("draws each compact seam once, as a hairline on its grid line", () => {
    expect(render(0, true)).toContain("left:50%;width:1px;top:0");
    // The inner seam starts a pixel past the root seam it meets.
    expect(render(1, true)).toContain("top:50%;height:1px;left:1px");
  });
});

it("classifies edge and center pane drops", () => {
  const rect = { x: 10, y: 20, width: 40, height: 20 };
  expect(dropRegionForPoint(rect, 11, 30)).toBe("left");
  expect(dropRegionForPoint(rect, 49, 30)).toBe("right");
  expect(dropRegionForPoint(rect, 30, 21)).toBe("top");
  expect(dropRegionForPoint(rect, 30, 39)).toBe("bottom");
  expect(dropRegionForPoint(rect, 30, 30)).toBe("center");
});

it("chooses deterministic directional keyboard targets", () => {
  const panes = {
    primary: { x: 0, y: 0, width: 20, height: 20 },
    upper: { x: 20, y: 0, width: 20, height: 10 },
    lower: { x: 20, y: 10, width: 20, height: 10 },
  };
  expect(directionalPaneTarget(panes, "primary", "right")).toBe("lower");
  expect(directionalPaneTarget(panes, "upper", "bottom")).toBe("lower");
  expect(directionalPaneTarget(panes, "primary", "left")).toBeNull();
});
