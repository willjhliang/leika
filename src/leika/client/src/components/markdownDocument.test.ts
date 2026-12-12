// Document caching, figure markup and the renderer's section tracking; the
// pipeline itself is pinned in markdown.test.ts.

import { createElement, Fragment, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, test, vi } from "vitest";

import { MARKDOWN_RENDER_MAX_SOURCE_BYTES as MAX } from "../markdown";
import { ViewerContext, type ViewerContextContents } from "../ViewerContext";
import * as markdownDocument from "./markdownDocument";
import {
  MARKDOWN_CACHE_MAX_CHARS,
  MARKDOWN_WARM_MAX_ASSETS,
  MARKDOWN_WARM_MAX_BYTES,
  recallMarkdown,
  rememberMarkdown,
  renderMarkdown,
  resetMarkdownDocumentCache,
  utf8BytesWithin,
  warmMarkdownBlob,
} from "./markdownDocument";
import {
  MarkdownImage,
  MarkdownMediaController,
  MarkdownPicture,
} from "./MarkdownMedia";
import { MarkdownRenderer } from "./MarkdownRenderer";
import { sectionAtScroll, type SectionLayout } from "./markdownSectionLayout";

/** The server of the test's viewer, under a path prefix. */
const SERVER = "wss://lab.test/proxy/8080";
const ROOT = "https://lab.test/proxy/8080/";
const markup = (node: ReactNode, controlled = false) =>
  renderToStaticMarkup(
    createElement(
      ViewerContext,
      { value: { server: SERVER } as ViewerContextContents },
      controlled ? createElement(MarkdownMediaController, null, node) : node,
    ),
  );
const html = (markdown: string, controlled = false) =>
  markup(
    createElement(
      Fragment,
      null,
      ...renderMarkdown(markdown).blocks.map((block) => block.element),
    ),
    controlled,
  );
const asset = (width: number, height: number) =>
  `/leika-assets/${"a".repeat(64)}.png?w=${width}&h=${height}`;
const figure = (linkedBy?: { href: string }) =>
  createElement(MarkdownImage, { alt: "Plot", linkedBy, src: asset(8, 8) });
const surfaceOf = (drawn: string) =>
  drawn.match(/<span\b[^>]*data-leika-inline-media[^>]*>.*?<\/span>/)?.[0];
const blob = (source: string) =>
  ({ size: source.length, text: () => Promise.resolve(source) }) as Blob;

afterEach(() => {
  resetMarkdownDocumentCache();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("the document cache", () => {
  test("the same document answers with the same tree until it is evicted", () => {
    const first = renderMarkdown("# Setup\n\ntext");
    expect(renderMarkdown("# Setup\n\ntext")).toBe(first);
    for (let i = 0; i < 8; i++) renderMarkdown(`# filler ${i}`);
    expect(renderMarkdown("# Setup\n\ntext")).not.toBe(first);
  });

  test.each([
    ["x".repeat(MAX), MAX, true],
    ["x".repeat(MAX + 1), MAX, false],
    ["🙂", 4, true],
    ["🙂", 3, false],
  ])("UTF-8 admission of %#", (source, limit, admitted) => {
    expect(utf8BytesWithin(source, limit)).toBe(admitted);
  });

  test("an oversized document is a visible status, not a parse", () => {
    const document = renderMarkdown("x".repeat(MAX + 1));
    const drawn = markup(document.blocks[0].element);
    expect(document.headings).toEqual([]);
    expect(drawn).toContain('role="status"');
    expect(drawn).toContain(
      "This document is larger than 1 MiB, the most Leika renders as Markdown.",
    );
  });

  test("documents and preview text share one bound on the source they hold", () => {
    const document = renderMarkdown("# Report");
    const half = MARKDOWN_CACHE_MAX_CHARS / 2;
    const first = "a".repeat(half);
    const text = new Blob();
    rememberMarkdown(first, first, document);
    rememberMarkdown(text, "b".repeat(half));
    // Touched, so the preview text is now the least recently used.
    expect(recallMarkdown(first)?.document).toBe(document);
    rememberMarkdown("c".repeat(half), "c".repeat(half), document);
    expect(recallMarkdown(text)).toBeUndefined();
    expect(recallMarkdown(first)?.document).toBe(document);
    const tooLarge = "x".repeat(MAX + 1);
    rememberMarkdown(tooLarge, tooLarge, document);
    expect(recallMarkdown(tooLarge)).toBeUndefined();
  });

  test("a preview's text is found by its exact Blob until reset", () => {
    const text = new Blob(["# Report"]);
    rememberMarkdown(text, "# Report");
    const document = renderMarkdown("# Report");
    expect(recallMarkdown(text)?.source).toBe("# Report");
    expect(recallMarkdown(new Blob(["# Report"]))).toBeUndefined();
    expect(recallMarkdown("# Report")?.document).toBe(document);
    resetMarkdownDocumentCache();
    expect(recallMarkdown(text)).toBeUndefined();
    expect(renderMarkdown("# Report")).not.toBe(document);
  });

  test("reset stops a warm decode from fetching", async () => {
    const fetch = vi.fn(() => Promise.resolve(new Response()));
    vi.stubGlobal("fetch", fetch);
    let resolveText!: (source: string) => void;
    const text = () =>
      new Promise<string>((resolve) => (resolveText = resolve));
    warmMarkdownBlob({ size: 32, text } as Blob, SERVER);
    resetMarkdownDocumentCache();
    resolveText("![plot](/leika-assets/a.png?w=1&h=1)");
    await Promise.resolve();
    expect(fetch).not.toHaveBeenCalled();
  });

  test("warming prefetches each image once, within its bounds", async () => {
    const fetch = vi.fn(() => Promise.resolve(new Response()));
    vi.stubGlobal("fetch", fetch);
    const assets = Array.from(
      { length: MARKDOWN_WARM_MAX_ASSETS + 2 },
      (_, index) => `![${index}](/leika-assets/${index}.png?w=1&h=1)`,
    );
    warmMarkdownBlob(blob([...assets, assets[0]].join("\n")), SERVER);
    await Promise.resolve();
    expect(fetch).toHaveBeenCalledTimes(MARKDOWN_WARM_MAX_ASSETS);
    // From the server's root, where the image will ask for it.
    expect(fetch).toHaveBeenCalledWith(`${ROOT}leika-assets/0.png?w=1&h=1`);

    const tooLarge = vi.fn(() => Promise.resolve(""));
    warmMarkdownBlob(
      {
        size: MARKDOWN_WARM_MAX_BYTES + 1,
        text: tooLarge,
      } as unknown as Blob,
      SERVER,
    );
    expect(tooLarge).not.toHaveBeenCalled();
  });
});

describe("figures and links", () => {
  test("a served figure reserves its measured size and loads lazily", () => {
    // The document lays out once instead of reflowing as each figure lands.
    const drawn = markup(
      createElement(MarkdownImage, { alt: "Plot", src: asset(640, 360) }),
    );
    for (const attribute of [
      'width="640"',
      'height="360"',
      'alt="Plot"',
      'loading="lazy"',
      'decoding="async"',
    ]) {
      expect(drawn).toContain(attribute);
    }
  });

  test("the server's URLs in a document are fetched from its root", () => {
    const drawn = html(
      "![Plot](/leika-assets/plot.png) [Data](/leika-assets/data.csv) [Top](#top)",
    );
    expect(drawn).toContain(`src="${ROOT}leika-assets/plot.png"`);
    expect(drawn).toContain(`href="${ROOT}leika-assets/data.csv"`);
    expect(drawn).toContain('href="#top"');
  });

  test("an external figure is a link and causes no image request", () => {
    const drawn = html("![Plot](https://example.com/plot.png)");
    expect(drawn).toContain('href="https://example.com/plot.png"');
    expect(drawn).toContain(">Plot</a>");
    expect(drawn).not.toContain("<img");
  });

  test("a controlled figure has one accessible expand control", () => {
    const surface = surfaceOf(markup(figure(), true));
    expect(surface).toMatch(/^<span\b[^>]*><img\b/);
    expect(surface?.match(/<button\b/g)).toHaveLength(1);
    expect(surface).toContain('aria-label="Expand image: Plot"');
  });

  test("a linked figure keeps link and expand as sibling actions", () => {
    const surface = surfaceOf(
      markup(figure({ href: "https://example.com/report" }), true),
    );
    expect(surface).toMatch(
      /^<span\b[^>]*><a\b[^>]*><img\b[^>]*\/><\/a><button\b/,
    );
    expect(surface?.match(/<a\b[^>]*>.*?<\/a>/)?.[0]).not.toContain("<button");
    expect(surface?.match(/<button\b/g)).toHaveLength(1);
  });

  test("an ordinary text link remains ordinary", () => {
    const drawn = html("[Read report](https://example.com/report)", true);
    const link = drawn.match(/<a\b[^>]*>.*?<\/a>/)?.[0];
    expect(link).toContain('href="https://example.com/report"');
    expect(link).toContain(">Read report</a>");
    expect(link).not.toContain("<button");
  });

  test("a controlled picture admits only its fallback image", () => {
    const source = createElement("source", {
      srcSet: "https://example.com/wide.png 2x",
    });
    const drawn = markup(
      createElement(MarkdownPicture, null, source, figure()),
      true,
    );
    for (const absent of ["<picture", "<source", "example.com/wide.png"]) {
      expect(drawn).not.toContain(absent);
    }
    expect(drawn).toContain("<img");
    expect(drawn).toContain("data-leika-inline-media");
  });

  test("a caption under a figure is still markdown", () => {
    // The size rides in the URL because an `<img>` line would open an HTML
    // block and stop Markdown until the next blank line.
    expect(html(`![Plot](${asset(8, 8)})\n*Figure 1*`)).toContain(
      "<em>Figure 1</em>",
    );
  });

  test("the renderer draws a prepared document without parsing its source", () => {
    const source = "# Prepared report\n\n" + "Long paragraph. ".repeat(36_000);
    const document = renderMarkdown(source);
    const parse = vi.spyOn(markdownDocument, "renderMarkdown");
    const drawn = markup(createElement(MarkdownRenderer, { document }, source));
    expect(drawn).toContain('id="user-content-prepared-report"');
    expect(parse).not.toHaveBeenCalled();
  });
});

describe("direction", () => {
  test("each block, a table's scroll wrapper included, runs from its own text", () => {
    const drawn = html("שלום\n\n| a |\n|---|\n| b |");
    expect(drawn).toMatch(/^<p dir="auto">שלום<\/p>/);
    expect(drawn).toContain('<div class="typeset-scroll" dir="auto"><table>');
  });
});

describe("the section being read", () => {
  const layout = (
    sections: SectionLayout["sections"],
    overrides: Partial<SectionLayout> = {},
  ): SectionLayout => ({
    first: sections[0]?.fragment ?? null,
    sections,
    viewportHeight: 300,
    clientHeight: 300,
    scrollHeight: 1_200,
    ...overrides,
  });

  test.each([
    // [scrollTop, expected] at an ordinary line, before any heading and at
    // the end, where short last sections can never reach the line.
    [
      layout([
        { fragment: "one", top: 80 },
        { fragment: "two", top: 220 },
      ]),
      0,
      "one",
    ],
    [
      layout([
        { fragment: "one", top: 80 },
        { fragment: "two", top: 220 },
      ]),
      200,
      "two",
    ],
    [
      layout([{ fragment: "second", top: 100 }], { first: "missing-first" }),
      50,
      "missing-first",
    ],
    [
      layout(
        [
          { fragment: "intro", top: 0 },
          { fragment: "results", top: 400 },
          { fragment: "appendix", top: 520 },
        ],
        { scrollHeight: 600 },
      ),
      300,
      "results",
    ],
    // A document that fits is at its end from the start.
    [
      layout(
        [
          { fragment: "report", top: 0 },
          { fragment: "files", top: 80 },
        ],
        { scrollHeight: 300 },
      ),
      0,
      "report",
    ],
  ])("%#: at %i the reader is in %s", (measured, scrollTop, expected) => {
    expect(sectionAtScroll(measured, scrollTop)).toBe(expected);
  });

  test("does not scan every cached heading on each scroll frame", () => {
    let reads = 0;
    const sections = Array.from({ length: 8_192 }, (_, index) => ({
      fragment: `section-${index}`,
      get top() {
        reads += 1;
        return index * 50;
      },
    }));
    const measured = layout(sections, { scrollHeight: 500_000 });
    expect(sectionAtScroll(measured, 0)).toBe("section-0");
    expect(sectionAtScroll(measured, 100_000)).toBe("section-2000");
    expect(sectionAtScroll(measured, 250_000)).toBe("section-5000");
    expect(reads).toBeLessThan(100);
  });
});
