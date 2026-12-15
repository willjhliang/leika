import { describe, expect, it } from "vitest";

import {
  parseFigure,
  plotlyThemes,
  setThemeTemplates,
  type ThemeTemplates,
  themedFigure,
} from "./plotlyPayload";

// Node 24 lacks the browsers' Uint8Array.fromBase64; this one also throws on
// text that is not base64.
Uint8Array.fromBase64 ??= (base64) =>
  Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));

const templates = JSON.parse(
  '{"light":{"name":"white"},"dark":{"name":"dark","layout":{"margin":{"l":48,"t":40}}}}',
) as ThemeTemplates;

const plotlyFigure = (
  figureJson: string,
  colorScheme: "light" | "dark",
  topMargin?: number,
) => themedFigure(parseFigure(figureJson), templates, colorScheme, topMargin);

/** Plotly's base64 spec of `values` as `dtype`, as plotly.py writes it. */
function spec(
  Typed: { from(values: number[]): ArrayBufferView },
  dtype: string,
  values: number[],
  shape?: string,
) {
  const view = Typed.from(values);
  const bytes = new Uint8Array(view.buffer, view.byteOffset, view.byteLength);
  const bdata = btoa(String.fromCharCode(...bytes));
  return shape === undefined ? { dtype, bdata } : { dtype, bdata, shape };
}

describe("themedFigure", () => {
  it("extracts Plotly inputs, themes the figure, pins UI revision and drops the logo", () => {
    expect(
      plotlyFigure(
        '{"data":[{"x":[1]}],"layout":{"title":"A","uirevision":"old"},"config":{"responsive":true}}',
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
      "light",
      68,
    );
    expect(layout.template).toBe("own");
    expect(config).toEqual({ displaylogo: true });
  });

  it("gives the viewer's template a top margin, with any title below it", () => {
    expect(plotlyFigure('{"data":[]}', "dark", 68).layout).toEqual({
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

  it("themes a parsed figure again without new data", () => {
    const figure = parseFigure('{"data":[{"x":[1, 2]}]}');
    expect(themedFigure(figure, templates, "dark").data).toBe(
      themedFigure(figure, templates, "light", 68).data,
    );
  });
});

describe("parseFigure", () => {
  it("decodes typed-array specs in traces, as Plotly does, and leaves the layout's", () => {
    const figure = {
      data: [
        {
          x: spec(Float64Array, "f8", [0.5, -2, 1e300]),
          marker: { color: spec(Uint8Array, "u1", [1, 2, 3]) },
          z: spec(Int16Array, "i2", [1, 2, 3, 4, 5, 6], "2, 3"),
          w: spec(Int32Array, "int32", [1, 2, 3, 4, 5, 6, 7, 8], "2,2,2"),
          text: ["a", "b"],
        },
      ],
      layout: { xaxis: { tickvals: spec(Float32Array, "f4", [0.25, 4]) } },
    };
    const { data, layout } = parseFigure(JSON.stringify(figure));
    const [trace] = data as Record<string, unknown>[];
    expect(trace.x).toEqual(new Float64Array([0.5, -2, 1e300]));
    expect(trace.marker).toEqual({ color: new Uint8Array([1, 2, 3]) });
    expect(trace.z).toEqual([
      new Int16Array([1, 2, 3]),
      new Int16Array([4, 5, 6]),
    ]);
    expect(trace.w).toEqual([
      [new Int32Array([1, 2]), new Int32Array([3, 4])],
      [new Int32Array([5, 6]), new Int32Array([7, 8])],
    ]);
    expect(trace.text).toEqual(["a", "b"]);
    expect(layout).toEqual(figure.layout);
  });

  it("leaves a spec Plotly would refuse for Plotly to report", () => {
    const refused = [
      { dtype: "c16", bdata: "AAAA" },
      { dtype: "f8", bdata: "not base64!" },
      { dtype: "f8", bdata: "AAAA" },
      { dtype: "u1", bdata: "AAAA", shape: "1,1,1,3" },
    ];
    const { data } = parseFigure(JSON.stringify({ data: [{ x: refused }] }));
    expect(data).toEqual([{ x: refused }]);
  });
});

describe("setThemeTemplates", () => {
  it("parses the server's templates once, keeping them through a replay", () => {
    const json = '{"light":{"name":"white"},"dark":{"name":"dark"}}';
    expect(plotlyThemes.get().templates).toBeNull();
    setThemeTemplates(json);
    const parsed = plotlyThemes.get().templates;
    expect(parsed?.dark).toEqual({ name: "dark" });
    setThemeTemplates(json);
    expect(plotlyThemes.get().templates).toBe(parsed);
    setThemeTemplates('{"light":{},"dark":{"name":"newer"}}');
    expect(plotlyThemes.get().templates?.dark).toEqual({ name: "newer" });
  });
});
