// Markdown rendered the way GitHub renders it: plain CommonMark plus GFM and
// GitHub's sanitized subset of inline HTML. Nothing is evaluated (an earlier
// MDX pipeline failed whole documents on `{` or `<br>`), and every string is a
// valid document. Parsing is independent of React, so large previews parse in
// a worker.

import type { Nodes, Root } from "hast";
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

/** How a tag name maps to the component that draws it. */
export type MarkdownComponents = RehypeReactOptions["components"];

/** The prefix sanitation gives every id a document names, as GitHub does, so
 * a document cannot take over an id the app uses. `href`s are not rewritten,
 * so following an in-document link adds it back. */
export const DOCUMENT_ID_PREFIX = "user-content-";

/** GitHub's allowlist (nothing that can run survives), plus `data:` image
 * sources, which Leika uses to inline local images (`add_text`'s
 * `image_root`). */
const schema = {
  ...defaultSchema,
  clobberPrefix: DOCUMENT_ID_PREFIX,
  protocols: {
    ...defaultSchema.protocols,
    src: [...(defaultSchema.protocols?.src ?? []), "data"],
  },
};

/** Length past which a `data:` URL is swapped for a short numbered stand-in
 * before parsing and restored after. Inlined images are megabytes of base64
 * the parser would otherwise read as markdown (seconds instead of a fraction
 * of one). The swap is undone wherever the stand-in lands, code blocks
 * included. */
const EMBED_MIN_LENGTH = 1024;

const EMBED_URL_NAMESPACE_PREFIX = "data:,leika-embed-";
const EMBED_URL_NAMESPACE = /data:,leika-embed-(\d+):/g;

/** A stand-in prefix that occurs nowhere in the source: collision-free, found
 * in one pass rather than an attacker-driven series of `includes()` scans. */
function unusedEmbedPrefix(source: string): string {
  const used = new Set<string>();
  for (const match of source.matchAll(EMBED_URL_NAMESPACE)) used.add(match[1]);
  let namespace = 0;
  while (used.has(String(namespace))) namespace += 1;
  return `${EMBED_URL_NAMESPACE_PREFIX}${namespace}:`;
}

/** Swap every long `data:` URL for a numbered stand-in, keeping the originals.
 * The URL ends at whatever can end one in any syntax: whitespace, `)`, a
 * quote, `>` or a backtick. */
function liftEmbeds(source: string): {
  lifted: string;
  embeds: string[];
  embedPrefix: string;
} {
  const embeds: string[] = [];
  const embedPrefix = unusedEmbedPrefix(source);
  const lifted = source.replace(
    new RegExp(`data:[^\\s)"'\`<>]{${EMBED_MIN_LENGTH},}`, "g"),
    (url) => {
      embeds.push(url);
      return `${embedPrefix}${embeds.length - 1}`;
    },
  );
  return { lifted, embeds, embedPrefix };
}

/** Put the lifted URLs back. Safe after sanitation: a stand-in keeps the
 * `data:` protocol, which is all sanitation reads of a URL. */
function rehypeRestoreEmbeds() {
  return (
    tree: Root,
    file: { data: { embeds?: string[]; embedPrefix?: string } },
  ) => {
    const embeds = file.data.embeds ?? [];
    const embedPrefix = file.data.embedPrefix;
    if (embeds.length === 0 || embedPrefix === undefined) return;
    const standInPattern = new RegExp(`${embedPrefix}(\\d+)`, "g");
    const restore = (value: string): string =>
      value.replace(standInPattern, (standIn, index) => {
        return embeds[Number(index)] ?? standIn;
      });
    const visit = (node: Nodes): void => {
      if (node.type === "text" && node.value.includes(embedPrefix)) {
        node.value = restore(node.value);
      }
      if (node.type === "element") {
        for (const [name, value] of Object.entries(node.properties)) {
          if (typeof value === "string" && value.includes(embedPrefix)) {
            node.properties[name] = restore(value);
          }
        }
      }
      if ("children" in node) node.children.forEach(visit);
    };
    visit(tree);
  };
}

/** One heading, as a contents list needs it. */
export interface DocumentHeading {
  /** The link target without `#`: the page id less DOCUMENT_ID_PREFIX. */
  fragment: string;
  /** 1 for `#`, 6 for `######`. */
  level: number;
  /** The heading's text, markup flattened. */
  text: string;
}

const HEADING_TAGS = new Set(["h1", "h2", "h3", "h4", "h5", "h6"]);

/** Collect the headings from the final tree, after slugging and sanitation,
 * so every entry names an id that exists. Headings no `#` link could reach,
 * or with no text, are left out. */
function rehypeCollectHeadings() {
  return (tree: Root, file: { data: { headings?: DocumentHeading[] } }) => {
    const headings: DocumentHeading[] = [];
    const textOf = (node: Nodes): string =>
      node.type === "text"
        ? node.value
        : "children" in node
          ? node.children.map(textOf).join("")
          : "";
    const visit = (node: Nodes): void => {
      if (node.type === "element" && HEADING_TAGS.has(node.tagName)) {
        const id = node.properties.id;
        const text = textOf(node).trim();
        if (
          typeof id === "string" &&
          id.startsWith(DOCUMENT_ID_PREFIX) &&
          text !== ""
        ) {
          headings.push({
            fragment: id.slice(DOCUMENT_ID_PREFIX.length),
            level: Number(node.tagName.slice(1)),
            text,
          });
        }
        // A heading holds no headings; nothing below it to walk.
        return;
      }
      if ("children" in node) node.children.forEach(visit);
    };
    visit(tree);
    file.data.headings = headings;
  };
}

/** Levels below the shallowest heading present (not `h1`, since many files
 * start at `##`) that a contents list shows: three in all. */
const CONTENTS_DEPTH = 2;

/** The entries a contents list shows; none when fewer than two qualify. */
export function contentsOf(headings: DocumentHeading[]): DocumentHeading[] {
  if (headings.length === 0) return [];
  let shallowest = Number.POSITIVE_INFINITY;
  for (const heading of headings) {
    shallowest = Math.min(shallowest, heading.level);
  }
  const listed = headings.filter(
    (heading) => heading.level <= shallowest + CONTENTS_DEPTH,
  );
  return listed.length < 2 ? [] : listed;
}

/** The largest document, in UTF-8 bytes, that is rendered rather than offered
 * as a download. Compact Markdown can expand into many React and DOM nodes, so
 * this sits well below the 16 MiB plain-text preview limit. */
export const MARKDOWN_RENDER_MAX_SOURCE_BYTES = 1024 * 1024;

/** A rendered document: the tree to draw, and what is in it. */
export interface RenderedDocument {
  element: ReactElement;
  headings: DocumentHeading[];
}

interface ParsedDocument {
  tree: Root;
  headings: DocumentHeading[];
}

/** Sanitation runs after `rehype-raw` has turned inline HTML into elements it
 * can see, and before Leika's own passes so their marks survive. Slugs run
 * before sanitation so heading ids get its namespace, HTML headings included.
 * Built once: assembling a pipeline costs far more than running one. */
const parser = unified()
  .use(remarkParse)
  .use(remarkGfm)
  .use(remarkRehype, { allowDangerousHtml: true })
  .use(rehypeRaw)
  .use(rehypeSlug)
  .use(rehypeSanitize, schema)
  .use(rehypeRestoreEmbeds)
  .use(rehypeColorChips)
  .use(rehypeCollectHeadings);

/** A structured-cloneable, sanitized tree suitable for parsing in a worker. */
export function parseMarkdown(markdown: string): ParsedDocument {
  const { lifted, embeds, embedPrefix } = liftEmbeds(markdown);
  const data: {
    embeds: typeof embeds;
    embedPrefix: string;
    headings?: DocumentHeading[];
  } = { embeds, embedPrefix };
  const file = { value: lifted, data };
  const tree = parser.runSync(parser.parse(file), file);
  return { tree, headings: data.headings ?? [] };
}

/** Turn a parsed tree into React elements with `components`. */
export function createMarkdownCompiler(components: MarkdownComponents) {
  const compiler = unified().use(rehypeReact, {
    Fragment: runtime.Fragment,
    jsx: runtime.jsx,
    jsxs: runtime.jsxs,
    components,
  } as RehypeReactOptions);
  return ({ tree, headings }: ParsedDocument): RenderedDocument => ({
    element: compiler.stringify(tree),
    headings,
  });
}
