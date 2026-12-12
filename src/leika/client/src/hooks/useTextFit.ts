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

/** One hidden span every measure lays its text out in. */
let probe: HTMLSpanElement | null = null;

/** A measure of text's width, in CSS pixels, set in `element`'s font. The
 * text is laid out in a hidden span, so font features such as tabular
 * figures count as they do on screen. */
export function textMeasure(element: Element): (text: string) => number {
  const style = getComputedStyle(element);
  const font = Object.fromEntries(FONT.map((name) => [name, style[name]]));
  return (text) => {
    if (probe === null || !probe.isConnected) {
      probe = document.createElement("span");
      probe.ariaHidden = "true";
      Object.assign(probe.style, {
        position: "fixed",
        top: "0",
        left: "0",
        visibility: "hidden",
        pointerEvents: "none",
        whiteSpace: "pre",
      });
      document.body.append(probe);
    }
    Object.assign(probe.style, font);
    probe.textContent = text;
    return probe.getBoundingClientRect().width;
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
 * `ref` is attached to. The predicate is new whenever the box resizes or web
 * fonts load, and passes every text until the element is measured. */
export function useTextFit<T extends HTMLElement>() {
  const [element, ref] = React.useState<T | null>(null);
  const [fits, setFits] = React.useState<(text: string) => boolean>(
    () => () => true,
  );

  React.useLayoutEffect(() => {
    if (element === null) return;
    let mounted = true;
    const measure = () => {
      if (!mounted) return;
      const room = contentWidth(element);
      const width = textMeasure(element);
      setFits(() => (text: string) => width(text) <= room);
    };
    const unobserve = observeElementSize(element, measure);
    void document.fonts.ready.then(measure);
    return () => {
      mounted = false;
      unobserve();
    };
  }, [element]);

  return { ref, fits };
}
