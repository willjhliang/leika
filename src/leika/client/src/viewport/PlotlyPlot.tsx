import React from "react";
import { usePlotlyRenderer } from "../hooks/usePlotlyRenderer";
import { useColorScheme } from "../hooks/useColorScheme";
import { useElementSize } from "../hooks/useElementSize";
import { cn } from "../lib/utils";
import {
  type PlotlyFigure,
  parseFigure,
  type ThemeTemplates,
  themedFigure,
  plotlyThemes,
} from "./plotlyPayload";

/** How long a box must hold a size before the plot lays out to it, as in
 * Plotly's own resize handling. */
const SETTLE_MS = 100;

/** A pane figure's least top margin: room for the pane's title row and a
 * one-row mode bar below it (index.css), 63px in the comfortable style, with
 * a gap before the plot. */
const PANE_TOP_MARGIN = 68;
const MODE_BAR_GAP = 4;
/** A pane figure's top margin without the mode bar: room for the title row,
 * 36px in the comfortable style, and the gap. */
const PANE_TITLE_MARGIN = 40;

/** The least plot a pane keeps its mode bar's room for: Plotly's own floor
 * for what automargin may leave of a plot (`minreducedheight`). */
const USABLE_PLOT = 64;
/** The least plot worth drawing each way, about two tick labels. Less room
 * than the margins need would fail Plotly's layout. */
const LEAST_PLOT = 24;

/** Stands in for the templates until they arrive, drawing nothing. */
const UNTHEMED: ThemeTemplates = { light: {}, dark: {} };

type Margins = { l: number; r: number; t: number; b: number };
type Title = {
  text?: string;
  automargin?: boolean;
  pad?: { t?: number; b?: number };
  font?: { size?: number };
  subtitle?: { text?: string };
};

/** Plotly's margins where neither a layout nor its template sets them, the
 * height of a title line in its font size, which is 1.4 times Plotly's 12px
 * unless set, and the room automargin adds beside what a title reserves. */
const PLOTLY_MARGINS: Margins = { l: 80, r: 80, t: 100, b: 80 };
const TITLE_LINE = 1.3;
const TITLE_SIZE = 16.8;
const AUTOMARGIN_PUSH = 12;

/** The room Plotly keeps around a layout's plot, as an estimate made before
 * it draws: each margin from the layout, else its template, else Plotly's
 * default; on top, at least what a title with automargin reserves, its
 * padding and lines. Automargin may grow a side further for tick labels or a
 * legend, but only as far as the plot has room. */
function plotMargins(layout: Record<string, unknown>): Margins {
  type Part = { margin?: Partial<Margins>; title?: Title };
  const template = (layout.template as { layout?: Part } | undefined)?.layout;
  const own = layout as Part;
  const margins = { ...PLOTLY_MARGINS, ...template?.margin, ...own.margin };
  const title: Title = { ...template?.title, ...own.title };
  if (title.automargin) {
    const lines =
      (title.text ? title.text.split(/<br\s*\/?>/i).length : 0) +
      (title.subtitle?.text ? 1 : 0);
    const reserved =
      (title.pad?.t ?? 0) +
      (title.pad?.b ?? 0) +
      lines * TITLE_LINE * (title.font?.size ?? TITLE_SIZE);
    if (reserved > margins.t) margins.t = reserved + AUTOMARGIN_PUSH;
  }
  return margins;
}

/** The plot area a box of `width` by `height` leaves inside `figure`'s
 * margins, each way. */
function plotRoom({ layout }: PlotlyFigure, width: number, height: number) {
  const { l, r, t, b } = plotMargins(layout);
  return { width: width - l - r, height: height - t - b };
}

/** How far below the top of the plot drawn in `node` its mode bar reaches,
 * in whole pixels. */
function modeBarBottom(node: HTMLElement) {
  const bar = node.querySelector(".modebar");
  if (bar === null) return 0;
  const { top } = node.getBoundingClientRect();
  return Math.ceil(bar.getBoundingClientRect().bottom - top);
}

/** A Plotly figure filling its box's width, and its height, or `width /
 * aspect` when `aspect` is given, which the box reserves before it is
 * measured. A resize after a quiet spell lays the plot out at once; a run of
 * them, such as a drag, lays it out once they settle, the plot keeping its
 * size meanwhile. A box too small for the figure's margins and `LEAST_PLOT`
 * shows nothing, and draws once it has room. A plot that fails to load or
 * render shows a status line instead; the failed plot is already purged
 * beneath it. `inPane`, a figure that leaves its top margin to the viewer's
 * template keeps the pane's title row and mode bar above its title and plot,
 * however many rows the bar wraps to in a narrow pane; a pane too short for
 * that and a `USABLE_PLOT` leaves the mode bar out. */
export const PlotlyPlot = React.memo(function PlotlyPlot({
  figureJson,
  aspect,
  inPane = false,
  className,
}: {
  figureJson: string;
  aspect?: number;
  inPane?: boolean;
  className?: string;
}) {
  const box = useElementSize();
  const { width, height: boxHeight } = useSettledSize(box.width, box.height);
  const height = aspect === undefined ? boxHeight : width / aspect;
  const colorScheme = useColorScheme();
  const [paneTop, setPaneTop] = React.useState(PANE_TOP_MARGIN);
  // Parsed once: a new margin, theme or size draws the same data.
  const parsed = React.useMemo(() => parseFigure(figureJson), [figureJson]);
  // The plot draws once the server's templates have arrived.
  const templates = plotlyThemes((state) => state.templates) ?? UNTHEMED;
  const barred = React.useMemo(
    () =>
      themedFigure(
        parsed,
        templates,
        colorScheme,
        inPane ? paneTop : undefined,
      ),
    [parsed, templates, colorScheme, inPane, paneTop],
  );
  const short =
    inPane &&
    height > 0 &&
    plotRoom(barred, width, height).height < USABLE_PLOT;
  const figure = React.useMemo(() => {
    if (!short) return barred;
    const bare = themedFigure(
      parsed,
      templates,
      colorScheme,
      PANE_TITLE_MARGIN,
    );
    return { ...bare, config: { ...bare.config, displayModeBar: false } };
  }, [short, barred, parsed, templates, colorScheme]);
  const room = plotRoom(figure, width, height);
  const fits = room.width >= LEAST_PLOT && room.height >= LEAST_PLOT;
  const themed = templates !== UNTHEMED;
  const request = React.useMemo(
    () => ({
      figure,
      layout: { ...figure.layout, width, height, autosize: false },
      // A wrapped mode bar takes a deeper margin, and the plot draws again.
      onDraw:
        inPane && !short
          ? (node: HTMLElement) =>
              setPaneTop(
                Math.max(PANE_TOP_MARGIN, modeBarBottom(node) + MODE_BAR_GAP),
              )
          : undefined,
    }),
    [figure, width, height, inPane, short],
  );
  const { plotRef, message } = usePlotlyRenderer({
    request,
    ready: fits && themed,
  });
  return (
    <div
      ref={box.ref}
      className={cn("relative", className)}
      style={{ aspectRatio: aspect }}
    >
      {/* Hidden, not purged, while the box has no room: growing back redraws
          the plot in place. */}
      <div
        ref={plotRef}
        className={fits ? undefined : "invisible"}
        style={{ minHeight: height || undefined }}
      />
      {message === null ? null : (
        <div
          role="status"
          className="absolute inset-0 z-10 flex items-center justify-center text-sm text-muted-foreground"
        >
          {message}
        </div>
      )}
    </div>
  );
});

/** A box's size, following it at once after a quiet spell, and otherwise
 * once the box has held a size for `SETTLE_MS`. A box with no width, such as
 * a hidden one, keeps the last size, since there is nothing to lay out. */
function useSettledSize(width: number, height: number) {
  const [settled, setSettled] = React.useState({ width, height });
  const lastChange = React.useRef(Number.NEGATIVE_INFINITY);
  React.useEffect(() => {
    if (width <= 0) return;
    const now = performance.now();
    const quiet = now - lastChange.current >= SETTLE_MS;
    lastChange.current = now;
    const settle = () =>
      setSettled((size) =>
        size.width === width && size.height === height
          ? size
          : { width, height },
      );
    if (quiet) {
      settle();
      return;
    }
    const timer = setTimeout(settle, SETTLE_MS);
    return () => clearTimeout(timer);
  }, [width, height]);
  return settled;
}
