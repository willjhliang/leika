// Markdown as GitHub renders it: CommonMark, GFM and GitHub's sanitized subset
// of inline HTML. Nothing is evaluated, so every string is a valid document.
// Parsing is React-free, so large previews parse in a worker.

import type { Nodes, Root, RootContent } from "hast";
import type { ReactElement } from "react";
import * as runtime from "react/jsx-runtime";
import rehypeColorChips from "rehype-color-chips";
import rehypeRaw from "rehype-raw";
import rehypeReact, { type Options as RehypeReactOptions } from "rehype-react";
import rehypeSanitize, { defaultSchema } from "rehype-sanitize";
import rehypeSlug from "rehype-slug";
import remarkGfm from "remark-gfm";
import remarkParse from "remark-parse";
import remarkRehype from "remark-rehype";
import { unified } from "unified";

export type MarkdownComponents = RehypeReactOptions["components"];

/** Sanitation prefixes every id, as GitHub does, so a document cannot take an
 * id the app uses. Hrefs are not rewritten; following a link adds it back. */
export const DOCUMENT_ID_PREFIX = "user-content-";

/** The largest document, in UTF-8 bytes, rendered rather than offered as a
 * download: compact Markdown can expand into very many DOM nodes. */
export const MARKDOWN_RENDER_MAX_SOURCE_BYTES = 1024 * 1024;

/** One heading, as a contents list needs it. */
export interface DocumentHeading {
  /** The link target without `#`: the page id less DOCUMENT_ID_PREFIX. */
  fragment: string;
  level: number;
  text: string;
}

/** One top-level block of a parsed document. The signature is its tree
 * without source positions, so an unchanged block keeps its identity. */
export interface MarkdownBlock {
  index: number;
  node: RootContent;
  signature: string;
}

// Sanitation runs after `rehype-raw` turns inline HTML into elements, and
// slugs before it, so HTML headings get the prefix too. Built once: building a
// pipeline costs far more than running one. `data:` image sources are allowed
// for the images `add_text(image_root=...)` inlines.
const parser = unified()
  .use(remarkParse)
  .use(remarkGfm)
  .use(remarkRehype, { allowDangerousHtml: true })
  .use(rehypeRaw)
  .use(rehypeSlug)
  .use(rehypeSanitize, {
    ...defaultSchema,
    clobberPrefix: DOCUMENT_ID_PREFIX,
    protocols: {
      ...defaultSchema.protocols,
      src: [...(defaultSchema.protocols?.src ?? []), "data"],
    },
  })
  .use(rehypeColorChips);

// Long `data:` URLs are megabytes of base64 the parser would read as Markdown
// (seconds instead of a fraction of one), so they are swapped for numbered
// stand-ins in a namespace the source does not use, and put back wherever the
// stand-in lands. Sanitation reads only a URL's protocol, which is kept.
const STAND_IN = /data:,leika-embed-(\d+):/g;
const LONG_DATA_URL = /data:[^\s)"'`<>]{1024,}/g;

function liftEmbeds(source: string) {
  const used = new Set(Array.from(source.matchAll(STAND_IN), (m) => m[1]));
  let namespace = 0;
  while (used.has(String(namespace))) namespace += 1;
  const prefix = `data:,leika-embed-${namespace}:`;
  const embeds: string[] = [];
  const lifted = source.replace(
    LONG_DATA_URL,
    (url) => `${prefix}${embeds.push(url) - 1}`,
  );
  return { lifted, embeds, prefix };
}

const textOf = (node: Nodes): string =>
  node.type === "text"
    ? node.value
    : "children" in node
      ? node.children.map(textOf).join("")
      : "";

/** Restore the lifted URLs and collect the headings a `#` link can reach,
 * from the final tree so every entry names an id that exists. */
function finishTree(tree: Root, embeds: string[], prefix: string) {
  const standIn = new RegExp(`${prefix}(\\d+)`, "g");
  const restore = (value: string) =>
    value.includes(prefix)
      ? value.replace(standIn, (match, i) => embeds[Number(i)] ?? match)
      : value;
  const headings: DocumentHeading[] = [];
  const visit = (node: Nodes): void => {
    if (embeds.length > 0 && node.type === "text") {
      node.value = restore(node.value);
    }
    if (embeds.length > 0 && node.type === "element") {
      for (const [name, value] of Object.entries(node.properties)) {
        if (typeof value === "string") node.properties[name] = restore(value);
      }
    }
    if ("children" in node) node.children.forEach(visit);
    if (node.type !== "element" || !/^h[1-6]$/.test(node.tagName)) return;
    const { id } = node.properties;
    const text = textOf(node).trim();
    if (typeof id === "string" && id.startsWith(DOCUMENT_ID_PREFIX) && text) {
      headings.push({
        fragment: id.slice(DOCUMENT_ID_PREFIX.length),
        level: Number(node.tagName[1]),
        text,
      });
    }
  };
  visit(tree);
  return headings;
}

/** Parse and sanitize a document into structured-cloneable blocks. */
export function parseMarkdown(markdown: string): {
  blocks: MarkdownBlock[];
  headings: DocumentHeading[];
} {
  const { lifted, embeds, prefix } = liftEmbeds(markdown);
  const tree = parser.runSync(parser.parse(lifted)) as Root;
  const headings = finishTree(tree, embeds, prefix);
  const blocks = tree.children.map((child, index) => {
    const signature = JSON.stringify(child, (key, value) =>
      key === "position" ? undefined : value,
    );
    return { index, node: JSON.parse(signature) as RootContent, signature };
  });
  return { blocks, headings };
}

/** Compile one block to React elements with `components`. */
export function createMarkdownCompiler(components: MarkdownComponents) {
  const compiler = unified().use(rehypeReact, {
    Fragment: runtime.Fragment,
    jsx: runtime.jsx,
    jsxs: runtime.jsxs,
    components,
  } as RehypeReactOptions);
  return (node: RootContent): ReactElement =>
    compiler.stringify({ type: "root", children: [node] });
}

/** The headings a contents list shows: three levels from the shallowest one
 * present (many files start at `##`), or none when fewer than two qualify. */
export function contentsOf(headings: DocumentHeading[]): DocumentHeading[] {
  let shallowest = Infinity;
  for (const heading of headings) {
    shallowest = Math.min(shallowest, heading.level);
  }
  const listed = headings.filter((heading) => heading.level <= shallowest + 2);
  return listed.length < 2 ? [] : listed;
}
