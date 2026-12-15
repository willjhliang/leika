import * as React from "react";

import { observeElementSize } from "./useElementSize";

/** What sets the width of text, as `getComputedStyle` names it. */
const FONT = [
  "fontFamily",
  "fontSize",
  "fontStyle",
  "fontWeight",
  "fontStretch",
  "fontVariantNumeric",
  "fontFeatureSettings",
  "fontVariationSettings",
  "letterSpacing",
] as const;

/** One hidden span every measure lays its text out in, inside a box whose
 * strict containment makes it a layout root: a measure lays out the span
 * alone, never the page around it. */
let probe: HTMLSpanElement | null = null;
/** The font the probe is set in, as its cache key. */
let probeFont = "";

/** Widths measured in each font, keyed by font and then by text. A number
 * re-fits on every resize and every new value, mostly from texts measured
 * before. Measures taken while web fonts load are not kept, and loading a
 * font forgets them all. */
const measured = new Map<string, Map<string, number>>();
/** The most texts kept across fonts before the cache starts over. */
const MEASURED_LIMIT = 10_000;
let measuredCount = 0;

function forgetMeasures() {
  measured.clear();
  measuredCount = 0;
}

function probeIn(font: Record<string, string>, key: string): HTMLSpanElement {
  if (probe === null || !probe.isConnected) {
    const box = document.createElement("div");
    box.ariaHidden = "true";
    Object.assign(box.style, {
      position: "fixed",
      top: "0",
      left: "0",
      width: "0",
      height: "0",
      overflow: "hidden",
      contain: "strict",
      visibility: "hidden",
      pointerEvents: "none",
    });
    probe = document.createElement("span");
    probe.style.whiteSpace = "pre";
    box.append(probe);
    document.body.append(box);
    probeFont = "";
    document.fonts.addEventListener("loadingdone", forgetMeasures);
  }
  if (probeFont !== key) {
    Object.assign(probe.style, font);
    probeFont = key;
  }
  return probe;
}

/** A measure of text's width, in CSS pixels, set in `element`'s font. The
 * text is laid out in a hidden span, so font features such as tabular
 * figures count as they do on screen. */
export function textMeasure(element: Element): (text: string) => number {
  const style = getComputedStyle(element);
  const font = Object.fromEntries(FONT.map((name) => [name, style[name]]));
  const key = [devicePixelRatio, ...FONT.map((name) => font[name])].join("|");
  return (text) => {
    const widths = measured.get(key);
    const known = widths?.get(text);
    if (known !== undefined) return known;
    const span = probeIn(font, key);
    span.textContent = text;
    const width = span.getBoundingClientRect().width;
    if (document.fonts.status === "loaded") {
      if (measuredCount >= MEASURED_LIMIT) forgetMeasures();
      if (widths === undefined) measured.set(key, new Map([[text, width]]));
      else widths.set(text, width);
      measuredCount += 1;
    }
    return width;
  };
}

/** The width `element` gives its content, in CSS pixels. */
export function contentWidth(element: Element): number {
  const style = getComputedStyle(element);
  return (
    element.getBoundingClientRect().width -
    parseFloat(style.borderLeftWidth) -
    parseFloat(style.borderRightWidth) -
    parseFloat(style.paddingLeft) -
    parseFloat(style.paddingRight)
  );
}

/** Whether text fits, in its font, the content box of the element that
 * `ref` is attached to. The predicate is new whenever the box's width changes
 * or web fonts load, and passes every text until the element is measured. A
 * hidden element keeps the predicate it had, so showing it again at the same
 * width renders nothing. */
export function useTextFit<T extends HTMLElement>() {
  const [element, ref] = React.useState<T | null>(null);
  const [fits, setFits] = React.useState<(text: string) => boolean>(
    () => () => true,
  );

  React.useLayoutEffect(() => {
    if (element === null) return;
    let mounted = true;
    let measuredRoom: number | null = null;
    const measure = (fontsLoaded: boolean) => {
      if (!mounted) return;
      const room = contentWidth(element);
      if (room <= 0 || (room === measuredRoom && !fontsLoaded)) return;
      measuredRoom = room;
      const width = textMeasure(element);
      // Text no wider than its characters set side by side, with a digit to
      // spare for kerning, fits for sure. Each character is measured once
      // per font, so a streamed number's new values need no layout.
      const fitsApart = (text: string) => {
        let total = width("0");
        for (const char of text) total += width(char);
        return total <= room;
      };
      setFits(() => (text: string) => fitsApart(text) || width(text) <= room);
    };
    const unobserve = observeElementSize(element, ({ width }) => {
      // A hidden element has no box.
      if (width > 0) measure(false);
    });
    void document.fonts.ready.then(() => measure(true));
    return () => {
      mounted = false;
      unobserve();
    };
  }, [element]);

  return { ref, fits };
}
