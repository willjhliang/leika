import type { ColorScheme } from "../hooks/useColorScheme";
import { createStore } from "../store";

export interface PlotlyFigure {
  data: unknown;
  layout: Record<string, unknown>;
  config: Record<string, unknown>;
}

type Template = {
  layout?: {
    margin?: Record<string, unknown>;
    title?: Record<string, unknown>;
  };
};
export type ThemeTemplates = Record<ColorScheme, Template>;

/** The templates for figures without their own, null until they arrive,
 * and the JSON they were parsed from. */
export const plotlyThemes = createStore<{
  json: string | null;
  templates: ThemeTemplates | null;
}>({ json: null, templates: null });

/** Take the light and dark templates the server sends with Plotly's runtime,
 * parsing them once; a replay of the same templates changes nothing. */
export function setThemeTemplates(json: string): void {
  if (json !== plotlyThemes.get().json)
    plotlyThemes.set({ json, templates: JSON.parse(json) as ThemeTemplates });
}

type TypedArrayType = (new (buffer: ArrayBuffer) => ArrayLike<number>) & {
  BYTES_PER_ELEMENT: number;
};
/** Typed arrays by the dtype names Plotly reads. */
const TYPED_ARRAYS: Record<string, TypedArrayType | undefined> = {
  i1: Int8Array,
  u1: Uint8Array,
  u1c: Uint8ClampedArray,
  i2: Int16Array,
  u2: Uint16Array,
  i4: Int32Array,
  u4: Uint32Array,
  f4: Float32Array,
  f8: Float64Array,
  int8: Int8Array,
  uint8: Uint8Array,
  uint8c: Uint8ClampedArray,
  int16: Int16Array,
  uint16: Uint16Array,
  int32: Int32Array,
  uint32: Uint32Array,
  float32: Float32Array,
  float64: Float64Array,
};

declare global {
  // In every supported browser, but not yet in TypeScript's library.
  interface Uint8ArrayConstructor {
    fromBase64(base64: string): Uint8Array<ArrayBuffer>;
  }
}

/** What a Plotly typed-array spec, `{dtype, bdata, shape?}`, stands for, as
 * Plotly decodes it: a typed array, or for two or three dimensions, rows of
 * them. Undefined for a spec Plotly would refuse, left for Plotly to report. */
function decodeSpec({ dtype, bdata, shape }: Record<string, unknown>): unknown {
  const Typed = typeof dtype === "string" ? TYPED_ARRAYS[dtype] : undefined;
  if (Typed === undefined || typeof bdata !== "string") return undefined;
  if (!["undefined", "string", "number"].includes(typeof shape))
    return undefined;
  const dims = shape === undefined ? [] : String(shape).split(",").map(Number);
  if (dims.length > 3) return undefined;
  try {
    const bytes = Uint8Array.fromBase64(bdata);
    if (dims.length <= 1) return new Typed(bytes.buffer);
    const rowBytes = dims.at(-1)! * Typed.BYTES_PER_ELEMENT;
    let at = 0;
    const rows = (count: number) =>
      Array.from({ length: count }, () => {
        at += rowBytes;
        return new Typed(bytes.buffer.slice(at - rowBytes, at));
      });
    return dims.length === 2
      ? rows(dims[0])
      : Array.from({ length: dims[0] }, () => rows(dims[1]));
  } catch {
    return undefined;
  }
}

/** Replace, in place, the typed-array specs in a parsed figure's objects and
 * arrays of objects; arrays of values go unread. */
function decodeSpecs(node: Record<string, unknown> | unknown[]): void {
  const parent = node as Record<string | number, unknown>;
  for (const key of Array.isArray(node) ? node.keys() : Object.keys(node)) {
    const value = parent[key];
    if (value === null || typeof value !== "object") continue;
    if (Array.isArray(value)) {
      if (value[0] !== null && typeof value[0] === "object") decodeSpecs(value);
      continue;
    }
    const spec = value as Record<string, unknown>;
    const decoded = "bdata" in spec ? decodeSpec(spec) : undefined;
    if (decoded === undefined) decodeSpecs(spec);
    else parent[key] = decoded;
  }
}

/** The server's figure JSON, parsed, with the NumPy arrays its traces carry
 * as Plotly's base64 typed-array specs decoded once. Plotly decodes a spec
 * again on every draw, and so sees new data each time; traces holding their
 * arrays draw again, such as on a resize, without recomputing them. Layout
 * specs, as in a button's arguments, stay for Plotly to read where it does. */
export function parseFigure(figureJson: string): PlotlyFigure {
  const figure = JSON.parse(figureJson) as Partial<PlotlyFigure>;
  const { data, layout, config } = figure;
  if (Array.isArray(data)) decodeSpecs(data);
  return { data, layout: layout ?? {}, config: config ?? {} };
}

/** Plotly.react inputs for a parsed figure. One without its own template
 * takes the one for the viewer's color scheme, which, given `topMargin`,
 * keeps that much room above the figure's title and plot. The UI revision is
 * pinned so zoom and pan survive updates, and the mode bar leaves out
 * Plotly's logo unless the config asks for it. */
export function themedFigure(
  { data, layout, config }: PlotlyFigure,
  templates: ThemeTemplates,
  colorScheme: ColorScheme,
  topMargin?: number,
): PlotlyFigure {
  let theme = templates[colorScheme];
  if (topMargin !== undefined)
    theme = {
      ...theme,
      layout: {
        ...theme.layout,
        margin: { ...theme.layout?.margin, t: topMargin },
        // A title sits below that room and deepens the margin to fit.
        title: {
          ...theme.layout?.title,
          automargin: true,
          pad: { t: topMargin },
        },
      },
    };
  return {
    data,
    layout: {
      ...layout,
      template: layout.template ?? theme,
      uirevision: "true",
    },
    config: { displaylogo: false, ...config },
  };
}
