import { DOCUMENT_ID_PREFIX, type DocumentHeading } from "../markdown";

/** How far below the frame's top a heading still counts as reached: a carried
 * link lands it flush, a reduced-motion jump leaves typeset's scroll margin. */
const SECTION_LINE_PX = 24;

/** Headings' positions in the frame's scroll coordinates, sorted, measured
 * once per layout change so scrolling asks the DOM for no layout. */
export interface SectionLayout {
  /** The section a reader is in before reaching any heading. */
  first: string | null;
  sections: { fragment: string; top: number }[];
  viewportHeight: number;
  clientHeight: number;
  scrollHeight: number;
}

export function measureSections(
  frame: HTMLElement,
  headings: DocumentHeading[],
): SectionLayout {
  const box = frame.getBoundingClientRect();
  const sections = [];
  for (const { fragment } of headings) {
    const id = CSS.escape(DOCUMENT_ID_PREFIX + fragment);
    const element = frame.querySelector(`#${id}`);
    if (element === null) continue;
    const top = element.getBoundingClientRect().top - box.top + frame.scrollTop;
    sections.push({ fragment, top });
  }
  sections.sort((a, b) => a.top - b.top);
  return {
    first: headings[0]?.fragment ?? null,
    sections,
    viewportHeight: box.height,
    clientHeight: frame.clientHeight,
    scrollHeight: frame.scrollHeight,
  };
}

/** The section being read: the last heading at or above the line. At the end
 * of the scroll, where short last sections never reach the line, the topmost
 * heading on screen instead of one scrolled away. */
export function sectionAtScroll(
  layout: SectionLayout,
  scrollTop: number,
): string | null {
  const { sections } = layout;
  // Binary search for the first heading below the line.
  let low = 0;
  let high = sections.length;
  while (low < high) {
    const middle = Math.floor((low + high) / 2);
    if (sections[middle].top <= scrollTop + SECTION_LINE_PX) low = middle + 1;
    else high = middle;
  }
  const reached = sections[low - 1];
  const next = sections[low];
  const atEnd =
    layout.scrollHeight > layout.clientHeight &&
    scrollTop + layout.clientHeight >= layout.scrollHeight - 1;
  if (
    atEnd &&
    next !== undefined &&
    next.top < scrollTop + layout.viewportHeight &&
    (reached === undefined || reached.top < scrollTop)
  )
    return next.fragment;
  return reached?.fragment ?? layout.first;
}
