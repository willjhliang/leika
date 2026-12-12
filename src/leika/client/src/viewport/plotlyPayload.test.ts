import { describe, expect, it } from "vitest";

import { plotlyFigure } from "./plotlyPayload";

const templates =
  '{"light":{"name":"white"},"dark":{"name":"dark","layout":{"margin":{"l":48,"t":40}}}}';

describe("plotlyFigure", () => {
  it("extracts Plotly inputs, themes the figure, pins UI revision and drops the logo", () => {
    expect(
      plotlyFigure(
        '{"data":[{"x":[1]}],"layout":{"title":"A","uirevision":"old"},"config":{"responsive":true}}',
        templates,
        "light",
      ),
    ).toEqual({
      data: [{ x: [1] }],
      layout: { title: "A", template: { name: "white" }, uirevision: "true" },
      config: { displaylogo: false, responsive: true },
    });
  });

  it("keeps a figure's own template and logo setting", () => {
    const { layout, config } = plotlyFigure(
      '{"data":[],"layout":{"template":"own"},"config":{"displaylogo":true}}',
      templates,
      "light",
      68,
    );
    expect(layout.template).toBe("own");
    expect(config).toEqual({ displaylogo: true });
  });

  it("gives the viewer's template a top margin, with any title below it", () => {
    expect(plotlyFigure('{"data":[]}', templates, "dark", 68).layout).toEqual({
      template: {
        name: "dark",
        layout: {
          margin: { l: 48, t: 68 },
          title: { automargin: true, pad: { t: 68 } },
        },
      },
      uirevision: "true",
    });
  });
});
