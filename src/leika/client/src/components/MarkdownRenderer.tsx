import React from "react";

import { cn } from "@/lib/utils";
import {
  contentsOf,
  DOCUMENT_ID_PREFIX,
  type DocumentHeading,
  type RenderedDocument,
} from "../markdown";
import { renderMarkdown } from "./markdownDocument";
import { cancelMarkdownCarry, startMarkdownCarry } from "./markdownCarry";
import { MarkdownMediaController } from "./MarkdownMedia";
import {
  sectionAtScroll,
  type MeasuredSection,
  type SectionLayout,
} from "./markdownSectionLayout";

/** A `#fragment`'s target as written: percent-decoded where possible, else
 * as it stands, so a malformed escape matches nothing rather than throwing. */
function fragmentOf(href: string): string {
  const raw = href.slice(1);
  try {
    return decodeURIComponent(raw);
  } catch {
    return raw;
  }
}

/** The nearest scrollable ancestor; with `overflowing`, the nearest that
 * actually has something to scroll. */
function scrollFrameOf(
  element: HTMLElement,
  overflowing: boolean,
): HTMLElement | null {
  for (
    let node = element.parentElement;
    node !== null;
    node = node.parentElement
  ) {
    if (overflowing && node.scrollHeight <= node.clientHeight) continue;
    const { overflowY } = getComputedStyle(node);
    if (overflowY === "auto" || overflowY === "scroll") return node;
  }
  return null;
}

/** Answer an in-document link by scrolling the document itself: the address
 * bar belongs to the app, and an animated move shows the reader where they
 * went. The lookup adds the sanitizer's id prefix and is scoped to the
 * clicked document. A link to nothing does nothing. */
function followLinkWithinDocument(
  event: React.MouseEvent<HTMLElement>,
  carryOwner: object,
): void {
  const href = (event.target as HTMLElement).closest("a")?.getAttribute("href");
  if (href === undefined || href === null || !href.startsWith("#")) return;
  event.preventDefault();

  const id = DOCUMENT_ID_PREFIX + fragmentOf(href);
  const target = event.currentTarget.querySelector(`#${CSS.escape(id)}`);
  if (!(target instanceof HTMLElement)) return;

  // Reading resumes from the heading for a caret and a screen reader too;
  // focus without scrolling so the only motion is the animated one.
  target.tabIndex = -1;
  target.focus({ preventScroll: true });

  const frame = scrollFrameOf(target, true);
  if (
    frame === null ||
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  ) {
    cancelMarkdownCarry();
    target.scrollIntoView({ behavior: "auto", block: "start" });
    return;
  }
  startMarkdownCarry(frame, target, carryOwner);
}

/** Measure headings once, after layout changes, in document coordinates. */
function measureSectionLayout(
  frame: HTMLElement,
  headings: DocumentHeading[],
): SectionLayout {
  const box = frame.getBoundingClientRect();
  const scrollTop = frame.scrollTop;
  const sections: MeasuredSection[] = [];
  let ordered = true;
  let previousTop = -Infinity;
  for (const heading of headings) {
    const id = CSS.escape(DOCUMENT_ID_PREFIX + heading.fragment);
    const element = frame.querySelector(`#${id}`);
    if (!(element instanceof HTMLElement)) continue;
    const top = element.getBoundingClientRect().top - box.top + scrollTop;
    ordered &&= top >= previousTop;
    previousTop = top;
    sections.push({ fragment: heading.fragment, top });
  }
  return {
    first: headings[0]?.fragment ?? null,
    sections,
    ordered,
    viewportHeight: box.height,
    clientHeight: frame.clientHeight,
    scrollHeight: frame.scrollHeight,
  };
}

/** Which of `headings` the reader is in (see `sectionAtScroll`). Measured on
 * scroll and resize rather than observed: an IntersectionObserver finds no
 * heading in the middle of a long section. */
function useCurrentSection(
  headings: DocumentHeading[],
  navRef: React.RefObject<HTMLElement | null>,
): string | null {
  const [current, setCurrent] = React.useState<string | null>(null);
  React.useEffect(() => {
    const nav = navRef.current;
    if (nav === null) return;
    const frame = scrollFrameOf(nav, false);
    if (frame === null) return;

    let pending = 0;
    let layout = measureSectionLayout(frame, headings);
    let layoutChanged = false;
    // The entry the list was last moved for; see keepInView.
    let moved: string | null = null;
    const select = () => {
      pending = 0;
      if (layoutChanged) {
        layout = measureSectionLayout(frame, headings);
        layoutChanged = false;
      }
      const reached = sectionAtScroll(layout, frame.scrollTop);
      setCurrent(reached);
      if (reached !== moved) {
        moved = reached;
        keepInView(nav, reached);
      }
    };
    const schedule = () => {
      if (pending === 0) pending = requestAnimationFrame(select);
    };
    const remeasure = () => {
      layoutChanged = true;
      schedule();
    };
    select();
    frame.addEventListener("scroll", schedule, { passive: true });
    // A streamed or reloaded document moves its headings without a scroll.
    const resizes = new ResizeObserver(remeasure);
    resizes.observe(frame);
    const document_ = frame.querySelector(".typeset");
    if (document_ !== null) resizes.observe(document_);
    return () => {
      if (pending !== 0) cancelAnimationFrame(pending);
      frame.removeEventListener("scroll", schedule);
      resizes.disconnect();
    };
  }, [headings, navRef]);
  return current;
}

/** Scroll the contents list just enough to show the marked entry. By hand,
 * because `scrollIntoView` would also scroll the document's frame; and only
 * when the mark moves, so a reader can scroll the list away from it. */
function keepInView(nav: HTMLElement, fragment: string | null): void {
  if (fragment === null) return;
  const entry = nav.querySelector(`a[href="#${CSS.escape(fragment)}"]`);
  if (!(entry instanceof HTMLElement)) return;
  const list = nav.getBoundingClientRect();
  const box = entry.getBoundingClientRect();
  if (box.top < list.top) nav.scrollTop -= list.top - box.top;
  else if (box.bottom > list.bottom) nav.scrollTop += box.bottom - list.bottom;
}

/** The document's headings in a sticky column beside it (a list over the
 * margin would overlap wide tables), shown only where the container has room
 * for it and a full reading measure. No visible heading; screen readers get
 * the "Contents" label. */
function DocumentContents({ headings }: { headings: DocumentHeading[] }) {
  let shallowest = Number.POSITIVE_INFINITY;
  for (const heading of headings) {
    shallowest = Math.min(shallowest, heading.level);
  }
  const navRef = React.useRef<HTMLElement>(null);
  const current = useCurrentSection(headings, navRef);
  return (
    <nav
      ref={navRef}
      aria-label="Contents"
      className="sticky top-0 hidden max-h-[calc(100dvh-6rem)] self-start overflow-y-auto overscroll-contain pt-1 no-scrollbar @min-[67rem]/document:col-start-2 @min-[67rem]/document:row-start-1 @min-[67rem]/document:block"
      data-leika-document-contents
    >
      {/* Label size, not prose size: these name the document's parts. */}
      <ul className="text-sm">
        {headings.map((heading) => (
          <li key={heading.fragment}>
            {/* An ordinary in-document link, followed like one in the file. */}
            <a
              href={`#${heading.fragment}`}
              aria-current={heading.fragment === current ? "true" : undefined}
              // Colour, not weight: a re-wrapping entry would move the list.
              className={cn(
                "block py-1 leading-snug transition-colors",
                heading.fragment === current
                  ? "text-primary"
                  : "text-muted-foreground hover:text-foreground",
              )}
              style={{
                paddingLeft: `${0.75 + (heading.level - shallowest) * 0.75}rem`,
              }}
            >
              {heading.text}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}

/**
 * Draw a markdown document. `typeset` styles it, sized from its container;
 * `reading-measure` bounds how wide its blocks run.
 *
 * `contents` asks for the headings list beside the document; it appears only
 * where there is room and enough headings.
 */
export function MarkdownRenderer(props: {
  children?: string;
  contents?: boolean;
  /** Reuse the preview's parse, including documents too large to cache. */
  document?: RenderedDocument;
}) {
  const source = props.children ?? "";
  const carryOwner = React.useRef<object>(null);
  if (carryOwner.current === null) carryOwner.current = {};
  React.useEffect(
    () => () => cancelMarkdownCarry(carryOwner.current ?? undefined),
    [],
  );
  const { element, headings } = React.useMemo(
    () => props.document ?? renderMarkdown(source),
    [props.document, source],
  );
  // Stable across renders: the section tracking resubscribes when it changes.
  const wanted = props.contents === true;
  const listed = React.useMemo(
    () => (wanted ? contentsOf(headings) : []),
    [wanted, headings],
  );

  // Toggling the list changes only layout classes, so the document stays
  // mounted with its loaded figures, selection and scroll anchors.
  const showing = listed.length > 0;
  return (
    <MarkdownMediaController>
      <div
        className="@container/document"
        onClick={(event) =>
          followLinkWithinDocument(event, carryOwner.current!)
        }
      >
        {/* The list comes first in the DOM, so reaching it does not mean
            reading past the document, and is placed in the second column by
            hand: auto-placement would push the document to the next row. */}
        <div
          className={cn(
            showing &&
              "grid @min-[67rem]/document:grid-cols-[minmax(0,1fr)_10rem] @min-[67rem]/document:gap-x-6",
          )}
        >
          {showing ? <DocumentContents headings={listed} /> : null}
          <div
            className={cn(
              "typeset reading-measure",
              showing &&
                "@min-[67rem]/document:col-start-1 @min-[67rem]/document:row-start-1 @min-[67rem]/document:min-w-0",
            )}
          >
            {element}
          </div>
        </div>
      </div>
    </MarkdownMediaController>
  );
}
