import React from "react";

import { cn } from "@/lib/utils";
import {
  contentsOf,
  DOCUMENT_ID_PREFIX,
  type DocumentHeading,
} from "../markdown";
import { cancelMarkdownCarry, startMarkdownCarry } from "./markdownCarry";
import { renderMarkdown, type RenderedDocument } from "./markdownDocument";
import { MarkdownMediaController } from "./MarkdownMedia";
import { measureSections, sectionAtScroll } from "./markdownSectionLayout";

/** The nearest scrollable ancestor; with `overflowing`, the nearest that
 * has something to scroll. */
function scrollFrameOf(element: HTMLElement, overflowing: boolean) {
  for (let node = element.parentElement; node; node = node.parentElement) {
    if (overflowing && node.scrollHeight <= node.clientHeight) continue;
    const { overflowY } = getComputedStyle(node);
    if (overflowY === "auto" || overflowY === "scroll") return node;
  }
  return null;
}

/** Answer an in-document link by scrolling the document, not the address bar
 * (which belongs to the app), with a carry that shows where the reader went.
 * The target is looked up with the sanitizer's prefix, in this document. */
function followLinkWithinDocument(
  event: React.MouseEvent<HTMLElement>,
  owner: object,
): void {
  const href = (event.target as HTMLElement).closest("a")?.getAttribute("href");
  if (!href?.startsWith("#")) return;
  event.preventDefault();
  let fragment = href.slice(1);
  try {
    fragment = decodeURIComponent(fragment);
  } catch {
    // A malformed escape stays as written, and so matches nothing.
  }
  const id = CSS.escape(DOCUMENT_ID_PREFIX + fragment);
  const target = event.currentTarget.querySelector(`#${id}`);
  if (!(target instanceof HTMLElement)) return;
  // Reading resumes from the heading for a caret and a screen reader too.
  target.tabIndex = -1;
  target.focus({ preventScroll: true });
  const frame = scrollFrameOf(target, true);
  if (frame !== null && !matchMedia("(prefers-reduced-motion: reduce)").matches)
    return startMarkdownCarry(frame, target, owner);
  cancelMarkdownCarry();
  target.scrollIntoView({ block: "start" });
}

/** Scroll the contents list just enough to show the marked entry: by hand,
 * since `scrollIntoView` would scroll the document's frame too. */
function keepInView(nav: HTMLElement, fragment: string | null): void {
  if (fragment === null) return;
  const entry = nav.querySelector(`a[href="#${CSS.escape(fragment)}"]`);
  if (entry === null) return;
  const list = nav.getBoundingClientRect();
  const box = entry.getBoundingClientRect();
  if (box.top < list.top) nav.scrollTop -= list.top - box.top;
  else if (box.bottom > list.bottom) nav.scrollTop += box.bottom - list.bottom;
}

/** The heading the reader is in, measured on scroll and resize rather than
 * observed: an IntersectionObserver finds no heading mid-section. The list is
 * moved only when the mark moves, so a reader can scroll it away. */
function useCurrentSection(
  headings: DocumentHeading[],
  navRef: React.RefObject<HTMLElement | null>,
): string | null {
  const [current, setCurrent] = React.useState<string | null>(null);
  React.useEffect(() => {
    const nav = navRef.current;
    const frame = nav && scrollFrameOf(nav, false);
    if (!nav || !frame) return;
    let layout = measureSections(frame, headings);
    let stale = false;
    let pending = 0;
    let marked: string | null = null;
    const select = () => {
      pending = 0;
      if (stale) layout = measureSections(frame, headings);
      stale = false;
      const reached = sectionAtScroll(layout, frame.scrollTop);
      setCurrent(reached);
      if (reached !== marked) {
        marked = reached;
        keepInView(nav, reached);
      }
    };
    const schedule = () => {
      if (pending === 0) pending = requestAnimationFrame(select);
    };
    select();
    frame.addEventListener("scroll", schedule, { passive: true });
    // A streamed or reloaded document moves its headings without a scroll.
    const resizes = new ResizeObserver(() => {
      stale = true;
      schedule();
    });
    resizes.observe(frame);
    const typeset = frame.querySelector(".typeset");
    if (typeset !== null) resizes.observe(typeset);
    return () => {
      cancelAnimationFrame(pending);
      frame.removeEventListener("scroll", schedule);
      resizes.disconnect();
    };
  }, [headings, navRef]);
  return current;
}

/** The headings in a sticky column beside the document (a list over the
 * margin would overlap wide tables). */
function DocumentContents({ headings }: { headings: DocumentHeading[] }) {
  const navRef = React.useRef<HTMLElement>(null);
  const current = useCurrentSection(headings, navRef);
  const shallowest = headings.reduce(
    (level, heading) => Math.min(level, heading.level),
    Infinity,
  );
  return (
    <nav
      ref={navRef}
      aria-label="Table of contents"
      className="sticky top-0 hidden max-h-[calc(100dvh-6rem)] self-start overflow-y-auto overscroll-contain pt-1 no-scrollbar @min-[69.25rem]/preview:col-start-2 @min-[69.25rem]/preview:row-start-1 @min-[69.25rem]/preview:block"
      data-leika-document-contents
    >
      <ul className="text-sm">
        {headings.map(({ fragment, level, text }) => (
          <li key={fragment}>
            {/* Colour, not weight, marks it: a re-wrapping entry would move
                the list. Focus is ringed as a document link is, inset so the
                list's scroll edges do not clip it. */}
            <a
              href={`#${fragment}`}
              aria-current={fragment === current ? "location" : undefined}
              className={cn(
                "block rounded-sm py-1 leading-snug [overflow-wrap:anywhere] transition-colors focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring",
                fragment === current
                  ? "text-primary"
                  : "text-muted-foreground hover:text-foreground",
              )}
              style={{
                paddingLeft: `${0.75 + (level - shallowest) * 0.75}rem`,
              }}
            >
              {text}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}

/** Draw a Markdown document, from its source or from a `document` a preview
 * already prepared. `contents` asks for the headings list beside it, which
 * appears only where there are enough headings and a preview popup has room
 * for it beside a full measure: MediaPreview's `preview` container at 69.25rem,
 * leaving the document 67rem. The preview's contents corner shows at the same
 * width. */
export function MarkdownRenderer({
  children = "",
  contents = false,
  document,
}: {
  children?: string;
  contents?: boolean;
  document?: RenderedDocument;
}) {
  const [carryOwner] = React.useState(() => ({}));
  React.useEffect(() => () => cancelMarkdownCarry(carryOwner), [carryOwner]);
  const { blocks, headings } = React.useMemo(
    () => document ?? renderMarkdown(children),
    [document, children],
  );
  const listed = React.useMemo(
    () => (contents ? contentsOf(headings) : []),
    [contents, headings],
  );
  // Toggling the list changes only classes, so the document stays mounted
  // with its loaded figures, selection and scroll anchors. The list comes
  // first in the DOM and is placed in the second column by hand.
  const showing = listed.length > 0;
  return (
    <MarkdownMediaController>
      <div onClick={(event) => followLinkWithinDocument(event, carryOwner)}>
        <div
          className={cn(
            showing &&
              "@min-[69.25rem]/preview:grid @min-[69.25rem]/preview:grid-cols-[minmax(0,1fr)_10rem] @min-[69.25rem]/preview:gap-x-6",
          )}
        >
          {showing && <DocumentContents headings={listed} />}
          <div
            className={cn(
              "typeset reading-measure",
              showing &&
                "@min-[69.25rem]/preview:col-start-1 @min-[69.25rem]/preview:row-start-1 @min-[69.25rem]/preview:min-w-0",
            )}
          >
            {blocks.map((block) => block.element)}
          </div>
        </div>
      </div>
    </MarkdownMediaController>
  );
}
