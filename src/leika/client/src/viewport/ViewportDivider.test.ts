import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { computeLayoutGeometry, gridSpecForLayout } from "./gridLayout";
import type { ViewportLayout } from "./layoutModel";
import { ViewportDivider } from "./ViewportDivider";

// left | (top / bottom): the inner divider starts at the root divider's seam.
const layout: ViewportLayout = {
  version: 1,
  root: {
    type: "split",
    direction: "row",
    children: [
      { type: "pane", pane_id: "left" },
      {
        type: "split",
        direction: "column",
        children: [
          { type: "pane", pane_id: "top" },
          { type: "pane", pane_id: "bottom" },
        ],
        weights: [0.5, 0.5],
      },
    ],
    weights: [0.5, 0.5],
  },
};
const grid = gridSpecForLayout(layout, { width: 960, height: 700 });
const { dividers } = computeLayoutGeometry(
  layout.root,
  grid.columns,
  grid.rows,
);

function render(key: string, compact: boolean): string {
  const divider = dividers.find(
    (candidate) => candidate.path.length === (key === "root" ? 0 : 1),
  )!;
  return renderToStaticMarkup(
    React.createElement(ViewportDivider, {
      divider,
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
}

describe("ViewportDivider", () => {
  it("draws nothing at rest between comfortable cards", () => {
    const markup = render("root", false);
    expect(markup).toContain('role="separator"');
    expect(markup).toContain("opacity-0");
    expect(markup).not.toContain("--leika-hairline");
  });

  it("draws each compact seam once, as a hairline on its grid line", () => {
    const root = render("root", true);
    expect(root).toContain("bg-(--leika-hairline)");
    expect(root).toContain("left:50%;width:1px;top:0");
    // The inner seam starts a pixel past the root seam it meets.
    const inner = render("inner", true);
    expect(inner).toContain("top:50%;height:1px;left:1px");
  });
});
