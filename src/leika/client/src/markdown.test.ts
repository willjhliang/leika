// Pins the pipeline against what GitHub shows for the same README, and the
// worker's progressive parse against a whole one. Styling is measured e2e.

import { createElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, test } from "vitest";

import {
  patchDocument,
  renderMarkdown,
  type RenderedDocument,
} from "./components/markdownDocument";
import {
  MarkdownImage,
  MarkdownLink,
  MarkdownPicture,
} from "./components/MarkdownMedia";
import { PreviewImageSourcesContext } from "./filePreview";
import {
  contentsOf,
  createMarkdownCompiler,
  DOCUMENT_ID_PREFIX as PREFIX,
  parseMarkdown,
  type MarkdownComponents,
} from "./markdown";
import {
  ProgressiveMarkdownParser,
  type MarkdownPatch,
} from "./progressiveMarkdown";
import { ViewerContext, type ViewerContextContents } from "./ViewerContext";

/** Drawn by a viewer of a server under a path prefix, which documents' server
 * URLs resolve against. */
const inViewer = (...children: ReactNode[]) =>
  createElement(
    ViewerContext,
    {
      value: {
        server: "wss://lab.test/proxy/8080",
      } as ViewerContextContents,
    },
    ...children,
  );
const ROOT = "https://lab.test/proxy/8080/";
const renderWith = (components: MarkdownComponents) => {
  const compile = createMarkdownCompiler(components);
  return (markdown: string) =>
    renderToStaticMarkup(
      inViewer(
        ...parseMarkdown(markdown).blocks.map((block) => compile(block.node)),
      ),
    );
};
/** Unstyled, so the assertions read as HTML rather than as Tailwind. */
const html = renderWith({});
const withMedia = renderWith({
  a: MarkdownLink,
  img: MarkdownImage,
  picture: MarkdownPicture,
});
const drawn = (document: RenderedDocument) =>
  renderToStaticMarkup(inViewer(...document.blocks.map((b) => b.element)));
const asset = (width: number, height: number) =>
  `/leika-assets/${"a".repeat(64)}.png?w=${width}&h=${height}`;
const inlined = (fill: string) => `data:image/png;base64,${fill.repeat(2000)}`;

describe("what a document may contain", () => {
  test.each([
    // `<br>` is how tables get a second line, and how everyone writes it.
    ["one<br>two", "<p>one<br/>two</p>"],
    ["H<sub>2</sub>O", "<p>H<sub>2</sub>O</p>"],
    // typeset tells a block from inline code by its parent, as CSS does.
    ["```\nx\n```", "<pre><code>x\n</code></pre>"],
    ["`x`", "<p><code>x</code></p>"],
  ])("%j is drawn as GitHub draws it", (markdown, expected) => {
    expect(html(markdown)).toBe(expected);
  });

  const embedded = inlined("D");
  // The first stand-in the lifter would choose, as prose and as a source.
  const literal = "data:,leika-embed-0:0";
  test.each<[string, string, string[], string[]]>([
    // MDX read these as JavaScript and failed the whole document over them.
    [
      "braces are characters",
      "runs/seed{3,6} and {3.0, 6.0}",
      ["runs/seed{3,6} and {3.0, 6.0}"],
      [],
    ],
    [
      "kept inline HTML",
      "<details><summary>more</summary>text</details>",
      ["<summary>more</summary>"],
      [],
    ],
    ["dropped script", "<script>alert(1)</script>", [], ["alert"]],
    ["dropped handler", "<img src=x onerror=alert(1)>", [], ["onerror"]],
    [
      "dropped javascript: link",
      '<a href="javascript:alert(1)">x</a>',
      [],
      ["javascript:"],
    ],
    // `add_text(image_root=...)` resolves local images to data URLs.
    [
      "an inlined image",
      "![a](data:image/png;base64,AAAA)",
      ['src="data:image/png;base64,AAAA"'],
      [],
    ],
    [
      "a registered asset",
      "![plot](/leika-assets/abc123.png)",
      ['src="/leika-assets/abc123.png"'],
      [],
    ],
    // A preview shows these formats; the document allowlist does not.
    [
      "video and audio are not playable",
      '<video src="/movie.mp4" controls><source src="/movie.webm" type="video/webm">Video fallback</video>' +
        '<audio src="/sound.mp3" controls>Audio fallback</audio>',
      ["Video fallback", "Audio fallback"],
      ["<video", "<audio"],
    ],
    // Long data URLs are lifted before parsing and put back after.
    [
      "large inlined images, each its own",
      `![one](${inlined("A")})\n\n<img alt="two" src="${inlined("B")}">`,
      [`src="${inlined("A")}" alt="one"`, `alt="two" src="${inlined("B")}"`],
      [],
    ],
    [
      "a long data URL in a code block stays text",
      "```\n" + inlined("C") + "\n```",
      [inlined("C")],
      [],
    ],
    [
      "stand-ins never collide with authored text",
      `![embedded](${embedded})\n\n\`${literal}\` data:,leika-embed-0\n\n` +
        `<img alt="literal" src="${literal}">`,
      [
        `src="${embedded}" alt="embedded"`,
        `<code>${literal}</code>`,
        "data:,leika-embed-0",
        `alt="literal" src="${literal}"`,
      ],
      [],
    ],
    [
      "tables",
      "| a | b |\n|---|---|\n| 1 | 2 |",
      ["<table>", "<td>1</td>"],
      [],
    ],
    ["strikethrough", "~~gone~~", ["<del>gone</del>"], []],
    ["task lists", "- [x] done", ['type="checkbox"'], []],
    ["autolinks", "https://example.com", ['href="https://example.com"'], []],
    // Contents lists are written against GitHub's slugs.
    ["GitHub's slugs", "## W24 / W25", [`<h2 id="${PREFIX}w24--w25">`], []],
    [
      "a repeated heading",
      "# Setup\n\n# Setup",
      [`id="${PREFIX}setup"`, `id="${PREFIX}setup-1"`],
      [],
    ],
    // Every id on the page is the prefix plus what the document asked for.
    ["a hand-written id", '<h2 id="mine">x</h2>', [`id="${PREFIX}mine"`], []],
    [
      "a section's short name",
      '<a id="w24-w25"></a>\n\n## W24/W25: the mixture ratio',
      [`id="${PREFIX}w24-w25"`],
      [],
    ],
  ])("%s", (_, markdown, present, absent) => {
    const out = html(markdown);
    for (const text of present) expect(out).toContain(text);
    for (const text of absent) expect(out).not.toContain(text);
  });

  test("footnote ids, prefixed again, still answer their links", () => {
    const footnote = html("text[^1]\n\n[^1]: note");
    const [, href] = /href="#([^"]+)"/.exec(footnote) ?? [];
    expect(footnote).toContain(`id="${PREFIX}${href}"`);
  });

  test("no document fails to render", () => {
    // CommonMark has no syntax errors: anything that is not markup is text.
    for (const source of ["", "<", "{", "```", "|a|\n|-", "<div", "*[x"]) {
      expect(() => html(source)).not.toThrow();
    }
  });

  test("a responsive picture keeps source and image as direct children", () => {
    const picture = html(
      '<picture><source srcset="/wide.png 2x" src="/not-for-pictures.png" type="image/png" sizes="100vw" media="(min-width: 40rem)"><img src="/fallback.png" alt="Plot"></picture>',
    ).match(/<picture>.*?<\/picture>/)?.[0];
    // Source selection needs both to stay the picture's own children.
    expect(picture).toMatch(
      /^<picture><source\b[^>]*\/><img\b[^>]*\/><\/picture>$/,
    );
    expect(picture).toMatch(/<source\b[^>]*srcset=/i);
    expect(picture).toContain('media="(min-width: 40rem)"');
    expect(picture).toContain('src="/fallback.png"');
    expect(picture).toContain('alt="Plot"');
    // GitHub's picture allowlist is narrower than the browser's.
    for (const dropped of ["/not-for-pictures.png", "type=", "sizes="]) {
      expect(picture).not.toContain(dropped);
    }
  });

  test("a linked image remains the link's direct noninteractive content", () => {
    const out = html("[![Plot](/plot.png)](https://example.com/report)");
    const link = out.match(/<a\b[^>]*>.*<\/a>/)?.[0];
    expect(link).toMatch(/^<a\b[^>]*><img\b[^>]*\/><\/a>$/);
    expect(link).not.toContain("<button");
  });

  test("author rel attributes cannot remove external-link isolation", () => {
    const ordinary = withMedia(
      '<a href="https://example.com" target="_blank" rel="author">report</a>',
    );
    const image = withMedia(
      `<a href="https://example.com" target="_blank" rel="author"><img alt="Plot" src="${asset(8, 8)}"></a>`,
    );
    expect(image).toContain("<img");
    for (const out of [ordinary, image]) {
      const rel = /<a\b[^>]*\brel="([^"]+)"/.exec(out)?.[1].split(" ");
      expect(rel).toEqual(expect.arrayContaining(["noreferrer", "noopener"]));
      expect(rel).toHaveLength(new Set(rel).size);
    }
  });

  test("only Leika's assets and data images are drawn; the rest stay links", () => {
    // Unmeasured, they load eagerly; an asset from the server's root.
    for (const [source, src] of [
      ["/leika-assets/plot.png", `${ROOT}leika-assets/plot.png`],
      ["data:image/png;base64,AAAA", "data:image/png;base64,AAAA"],
    ]) {
      const out = withMedia(`![plot](${source})`);
      expect(out).toContain(`<img src="${src}" alt="plot"`);
      expect(out).not.toContain("loading=");
    }
    // A measured asset reserves its box, so it can be fetched lazily.
    const measured = withMedia(`![plot](${asset(640, 360)})`);
    for (const attribute of ['width="640"', 'height="360"', 'loading="lazy"']) {
      expect(measured).toContain(attribute);
    }
    for (const source of [
      "https://example.com/plot.png",
      "figures/plot.png",
      "data:text/html,plot",
    ]) {
      const out = withMedia(`![plot](<${source}>)`);
      expect(out).not.toContain("<img");
      expect(out).toMatch(/<a\b[^>]*>plot<\/a>/);
    }
  });

  test("a worker's cloned parse draws the same sanitized document", () => {
    const source =
      "# Heading\n\n<script>alert(1)</script>\n\n[unsafe](javascript:alert(1))\n\n![plot](relative.png)\n\n## Section\n\n|a|b|\n|-|-|\n|1|2|";
    const cloned = patchDocument(null, structuredClone(parseMarkdown(source)));
    expect(drawn(cloned)).toBe(drawn(renderMarkdown(source)));
    expect(cloned.headings).toEqual(renderMarkdown(source).headings);
    // While a streamed preview's images are pending, none is drawn.
    const lead = renderToStaticMarkup(
      inViewer(
        createElement(
          PreviewImageSourcesContext,
          { value: { pending: true } },
          ...cloned.blocks.map((block) => block.element),
        ),
      ),
    );
    expect(lead).toContain("Heading");
    for (const absent of ["<img", "<script", "javascript:"]) {
      expect(lead).not.toContain(absent);
    }
  });
});

describe("what a document says it contains", () => {
  test.each([
    // The fragment, not the id: a contents entry is an ordinary link.
    [
      "# Setup\n\n## Running it",
      [
        { fragment: "setup", level: 1, text: "Setup" },
        { fragment: "running-it", level: 2, text: "Running it" },
      ],
    ],
    [
      "## The `--seed` flag",
      [{ fragment: "the---seed-flag", level: 2, text: "The --seed flag" }],
    ],
    [
      "## A [link](https://x.test) in a heading",
      [
        {
          fragment: "a-link-in-a-heading",
          level: 2,
          text: "A link in a heading",
        },
      ],
    ],
    // Collected from the final tree, where HTML and Markdown are one.
    [
      '<h2 id="mine">Written by hand</h2>',
      [{ fragment: "mine", level: 2, text: "Written by hand" }],
    ],
    // Nothing to show for a name, and nothing a `#` could reach.
    ["## \n\ntext", []],
    ["Just prose.", []],
  ])("%j lists its headings", (markdown, expected) => {
    expect(parseMarkdown(markdown).headings).toEqual(expected);
  });

  test("every listed heading names an id on the page", () => {
    const source = "# Setup\n\n## Running it\n\n### Café\n";
    const page = html(source);
    for (const heading of parseMarkdown(source).headings) {
      expect(page).toContain(`id="${PREFIX}${heading.fragment}"`);
    }
  });

  test.each([
    // The depth counts from the shallowest heading present, not from `h1`.
    ["## A\n\n### B\n\n#### C\n\n##### D", ["A", "B", "C"]],
    ["# A\n\n## B\n\n### C\n\n#### D", ["A", "B", "C"]],
    // One entry is the title said twice; neither it nor none is a list.
    ["# Just a title\n\ntext", []],
    ["Prose with no headings.", []],
    ["# Title\n\n## First\n\n## Second", ["Title", "First", "Second"]],
    // Two headings, one too deep: a list of one is no list.
    ["# Title\n\n##### Aside", []],
  ])("%j has contents %j", (markdown, expected) => {
    const listed = contentsOf(parseMarkdown(markdown).headings);
    expect(listed.map((heading) => heading.text)).toEqual(expected);
  });

  test("contents handle more headings than a call takes arguments", () => {
    const headings = Array.from({ length: 150_000 }, (_, index) => ({
      fragment: `section-${index}`,
      level: index === 0 ? 1 : 2,
      text: `Section ${index}`,
    }));
    expect(contentsOf(headings)).toHaveLength(headings.length);
  });
});

describe("the progressive parser", () => {
  const streamed = (source: string, complete = true, images = true) =>
    ({ type: "source", source, complete, images }) as const;
  function drain(parser: ProgressiveMarkdownParser, patches: MarkdownPatch[]) {
    for (let count = 0; !patches.at(-1)?.complete && count < 2000; count++) {
      parser.accept({ type: "next" });
    }
    expect(patches.at(-1)?.complete).toBe(true);
  }

  test("sends bounded patches and waits for each acknowledgement", () => {
    const source =
      "# First\n\n" +
      ("A readable paragraph. ".repeat(30) + "\n\n").repeat(500);
    const patches: MarkdownPatch[] = [];
    const parser = new ProgressiveMarkdownParser((patch) =>
      patches.push(patch),
    );
    parser.accept(streamed(source));
    expect(patches).toHaveLength(1);
    expect(patches[0].renderedChars).toBeLessThan(source.length);
    parser.accept(streamed(source));
    expect(patches).toHaveLength(1);
    drain(parser, patches);
    const stages = new Set(patches.map((patch) => patch.renderedChars));
    expect(stages.size).toBeGreaterThan(3);
    expect(patches.every((patch) => patch.blocks.length <= 96)).toBe(true);
    const firstBlocks = patches.flatMap((patch) => patch.blocks);
    expect(firstBlocks.filter((block) => block.index === 0)).toHaveLength(1);
  });

  test("keeps CommonMark semantics across open constructs and forward references", () => {
    const source =
      "# Heading\n\n[forward][target]\n\n- outer\n  - nested\n\n" +
      "| a | b |\n| - | - |\n| 1 | 2 |\n\n```md\n# not a heading\n```\n\n" +
      "<div>\n\nNested **text**.\n\n</div>\n\n# Heading\n\n[target]: https://example.com\n";
    const patches: MarkdownPatch[] = [];
    let document = patchDocument(null, parseMarkdown(source.slice(0, 20)));
    const parser = new ProgressiveMarkdownParser((patch) => {
      patches.push(patch);
      document = patchDocument(document, patch);
    });
    for (let end = 24; end < source.length; end += 24) {
      parser.accept(streamed(source.slice(0, end), false));
      for (let i = 0; i < 10; i++) parser.accept({ type: "next" });
    }
    parser.accept(streamed(source));
    drain(parser, patches);
    expect(drawn(document)).toBe(drawn(renderMarkdown(source)));
    expect(document.headings).toEqual(renderMarkdown(source).headings);
  });

  test("late image preparation patches only the affected block", () => {
    const raw = "# Heading\n\n![figure](figure.png)\n\nA stable paragraph.\n";
    const prepared = raw.replace(
      "figure.png",
      "/leika-assets/figure.png?w=600&h=400",
    );
    const patches: MarkdownPatch[] = [];
    const parser = new ProgressiveMarkdownParser((patch) =>
      patches.push(patch),
    );
    parser.accept(streamed(raw, true, false));
    drain(parser, patches);
    const before = patches.length;
    parser.accept({ type: "next" });
    parser.accept(streamed(prepared));
    drain(parser, patches);
    const changed = patches.slice(before).flatMap((patch) => patch.blocks);
    expect(changed).toHaveLength(1);
    expect(changed[0].signature).toContain('"tagName":"img"');
  });
});
