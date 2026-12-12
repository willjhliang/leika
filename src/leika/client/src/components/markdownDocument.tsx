// The compiler every document shares, its cache, and image warming. Apart from
// MarkdownRenderer so non-components can use it (fast refresh wants component
// files to export only components).

import { cloneElement, type ReactElement } from "react";

import {
  createMarkdownCompiler,
  MARKDOWN_RENDER_MAX_SOURCE_BYTES as MAX_BYTES,
  parseMarkdown,
  type DocumentHeading,
  type MarkdownBlock,
} from "../markdown";
import { serverUrl } from "../SearchParamsUtils";
import { MarkdownImage, MarkdownLink, MarkdownPicture } from "./MarkdownMedia";

// typeset.css draws how documents look; components exist for what a tag does.
const compile = createMarkdownCompiler({
  a: MarkdownLink,
  img: MarkdownImage,
  picture: MarkdownPicture,
  // A wide table scrolls in its own wrapper rather than the whole document,
  // and the wrapper takes the block's direction.
  table: ({ dir, ...props }) => (
    <div className="typeset-scroll" dir={dir}>
      <table {...props} />
    </div>
  ),
});

/** A drawn document: keyed blocks, which React extends without replacing
 * earlier DOM, and its headings. */
export interface RenderedDocument {
  blocks: { signature: string; element: ReactElement }[];
  headings: DocumentHeading[];
}

/** Apply one parse's changed blocks, keeping the elements of unchanged ones.
 * Each block runs from its own text's start, so a right-to-left paragraph,
 * list or table lays out from the right beside left-to-right ones. */
export function patchDocument(
  document: RenderedDocument | null,
  patch: {
    blocks: MarkdownBlock[];
    count?: number;
    headings?: DocumentHeading[];
  },
): RenderedDocument {
  const blocks = document?.blocks.slice() ?? [];
  for (const { index, node, signature } of patch.blocks) {
    if (blocks[index]?.signature === signature) continue;
    const block =
      node.type === "element"
        ? { ...node, properties: { ...node.properties, dir: "auto" } }
        : node;
    blocks[index] = {
      signature,
      element: cloneElement(compile(block), { key: index }),
    };
  }
  if (patch.count !== undefined) blocks.length = patch.count;
  return { blocks, headings: patch.headings ?? document?.headings ?? [] };
}

/** Whether `source` is at most `limit` bytes as UTF-8, without encoding it. */
export function utf8BytesWithin(source: string, limit: number): boolean {
  let bytes = 0;
  for (const char of source) {
    const code = char.codePointAt(0)!;
    bytes += code < 0x80 ? 1 : code < 0x800 ? 2 : code < 0x10000 ? 3 : 4;
    if (bytes > limit) return false;
  }
  return true;
}

const OVERSIZED: RenderedDocument = {
  blocks: [
    {
      signature: "",
      element: (
        <p key="limit" role="status">
          This document is larger than 1 MiB, the most Leika renders as
          Markdown.
        </p>
      ),
    },
  ],
  headings: [],
};

/** Recently shown documents, least recently used first, bounded in entries
 * and in held characters. A source keys its document; a Blob keys the text a
 * preview read from it, so reopening a file needs neither a read nor a parse. */
const cache = new Map<
  string | Blob,
  { source: string; document?: RenderedDocument }
>();
const CACHE_ENTRIES = 8;
export const MARKDOWN_CACHE_MAX_CHARS = 2 * MAX_BYTES;
let cachedChars = 0;
let generation = 0;

export function recallMarkdown(key: string | Blob) {
  const entry = cache.get(key);
  if (entry !== undefined) {
    cache.delete(key);
    cache.set(key, entry);
  }
  return entry;
}

export function rememberMarkdown(
  key: string | Blob,
  source: string,
  document?: RenderedDocument,
): void {
  const replaced = cache.get(key);
  cache.delete(key);
  if (replaced !== undefined) cachedChars -= replaced.source.length;
  // Text past the render limit would push out everything else.
  if (source.length > MAX_BYTES) return;
  cache.set(key, { source, document });
  cachedChars += source.length;
  for (const [oldestKey, oldest] of cache) {
    if (cache.size <= CACHE_ENTRIES && cachedChars <= MARKDOWN_CACHE_MAX_CHARS)
      break;
    cache.delete(oldestKey);
    cachedChars -= oldest.source.length;
  }
}

/** Draw a document, reusing a recently drawn one. */
export function renderMarkdown(source: string): RenderedDocument {
  const known = recallMarkdown(source)?.document;
  if (known !== undefined) return known;
  if (!utf8BytesWithin(source, MAX_BYTES)) return OVERSIZED;
  const document = patchDocument(null, parseMarkdown(source));
  rememberMarkdown(source, source, document);
  return document;
}

export function resetMarkdownDocumentCache(): void {
  cache.clear();
  cachedChars = 0;
  generation += 1;
}

export const MARKDOWN_WARM_MAX_BYTES = 512 * 1024;
export const MARKDOWN_WARM_MAX_ASSETS = 128;

/** Prefetch the immutable images of a document warmed from the server at
 * `server` before it is opened, at the exact URLs (with `?w=&h=`) its images
 * will request. */
export function warmMarkdownBlob(blob: Blob, server: string): void {
  if (blob.size > MARKDOWN_WARM_MAX_BYTES) return;
  const started = generation;
  void blob.text().then((source) => {
    // A reconnect may have replaced the server these URLs belong to.
    if (started !== generation) return;
    const urls = new Set(
      source.match(/\/leika-assets\/[\w.-]+(?:\?w=\d+&h=\d+)?/g),
    );
    for (const url of [...urls].slice(0, MARKDOWN_WARM_MAX_ASSETS)) {
      void fetch(serverUrl(server, url)).catch(() => undefined);
    }
  });
}
