/** How far below the frame's top a heading still counts as reached: a
 * carried link lands it flush, a reduced-motion jump leaves typeset's
 * `scroll-margin`, and both must read as arrived. */
const SECTION_LINE_PX = 24;

/** A heading's stable position in the scroll frame's document coordinates. */
export interface MeasuredSection {
  fragment: string;
  top: number;
}

/** Everything section selection needs until the document next lays out. */
export interface SectionLayout {
  first: string | null;
  sections: readonly MeasuredSection[];
  ordered: boolean;
  viewportHeight: number;
  clientHeight: number;
  scrollHeight: number;
}

/** The section being read: the last heading at or above the line. At the
 * end of the scroll, where short last sections can never reach the line, the
 * topmost heading on screen instead of one scrolled away. Uses cached layout,
 * without asking the DOM to lay out. */
export function sectionAtScroll(
  layout: SectionLayout,
  scrollTop: number,
): string | null {
  const line = scrollTop + SECTION_LINE_PX;
  const bottom = scrollTop + layout.viewportHeight;
  const atEnd =
    layout.scrollHeight > layout.clientHeight &&
    scrollTop + layout.clientHeight >= layout.scrollHeight - 1;

  let reached = layout.first;
  let reachedTop = -Infinity;
  let topmostOnScreen: string | null = null;

  if (layout.ordered) {
    // Binary search: typeset headings are positioned in document order.
    let low = 0;
    let high = layout.sections.length;
    while (low < high) {
      const middle = low + Math.floor((high - low) / 2);
      if (layout.sections[middle].top <= line) low = middle + 1;
      else high = middle;
    }
    const reachedIndex = low - 1;
    if (reachedIndex >= 0) {
      const section = layout.sections[reachedIndex];
      reached = section.fragment;
      reachedTop = section.top;
    }
    const next = layout.sections[reachedIndex + 1];
    if (next !== undefined && next.top < bottom) {
      topmostOnScreen = next.fragment;
    }
  } else {
    // A heading positioned out of order: fall back to a source-order scan.
    for (const section of layout.sections) {
      if (section.top <= line) {
        reached = section.fragment;
        reachedTop = section.top;
      } else if (topmostOnScreen === null && section.top < bottom) {
        topmostOnScreen = section.fragment;
      }
    }
  }

  // Only when the reached heading has scrolled off the top.
  if (atEnd && topmostOnScreen !== null && reachedTop < scrollTop) {
    return topmostOnScreen;
  }
  return reached;
}
