// The renderer documents share, and its cache. Apart from MarkdownRenderer so
// non-components can use it (fast refresh wants component files to export
// only components).

import {
  createMarkdownCompiler,
  MARKDOWN_RENDER_MAX_SOURCE_BYTES,
  parseMarkdown,
  type MarkdownComponents,
  type RenderedDocument,
} from "../markdown";
import { MarkdownImage, MarkdownLink, MarkdownPicture } from "./MarkdownMedia";

// typeset.css draws how documents look; components exist only for what a tag
// does.
const components: MarkdownComponents = {
  // Links leave without a referrer.
  a: MarkdownLink,
  // Images reserve their measured size, gate what may load, and expand.
  img: MarkdownImage,
  picture: MarkdownPicture,
  // A wide table scrolls in typeset's wrapper rather than the whole document.
  table: (props) => (
    <div className="typeset-scroll">
      <table {...props} />
    </div>
  ),
};

export const compileMarkdown = createMarkdownCompiler(components);

/** Documents the cache keeps: a session's worth of reopened reports. */
const CACHE_LIMIT = 8;
/** The cache's bound on held source, in UTF-16 code units. */
export const MARKDOWN_CACHE_MAX_CHARS = 2 * MARKDOWN_RENDER_MAX_SOURCE_BYTES;
export const MARKDOWN_WARM_MAX_BYTES = 512 * 1024;
export const MARKDOWN_WARM_MAX_ASSETS = 128;

/** Recently shown documents, least recently used first. A source keys its
 * parse; a Blob keys the text a preview read from it, so reopening a file
 * needs neither a read nor a reparse. Changed text (including a changed
 * image, whose URL is content-addressed) is a new key. */
type CacheEntry = { source: string; document: RenderedDocument | null };
const cache = new Map<string | Blob, CacheEntry>();
let cachedChars = 0;
let warmGeneration = 0;

function cached(key: string | Blob): CacheEntry | undefined {
  const entry = cache.get(key);
  if (entry !== undefined) {
    // Reinsert so the map's order stays the order of last use.
    cache.delete(key);
    cache.set(key, entry);
  }
  return entry;
}

function remember(key: string | Blob, entry: CacheEntry): void {
  const replaced = cache.get(key);
  if (replaced !== undefined) cachedChars -= replaced.source.length;
  cache.delete(key);
  // Text past the render limit would push out everything else.
  if (entry.source.length > MARKDOWN_RENDER_MAX_SOURCE_BYTES) return;
  cache.set(key, entry);
  cachedChars += entry.source.length;
  while (cache.size > CACHE_LIMIT || cachedChars > MARKDOWN_CACHE_MAX_CHARS) {
    const [oldestKey, oldest] = cache.entries().next().value!;
    cache.delete(oldestKey);
    cachedChars -= oldest.source.length;
  }
}

export function markdownRenderAllowed(sizeBytes: number): boolean {
  return sizeBytes <= MARKDOWN_RENDER_MAX_SOURCE_BYTES;
}

/** Count UTF-8 bytes without allocating an equally large encoded copy. */
export function markdownSourceBytesAtMost(
  source: string,
  maximum: number,
): number | null {
  let bytes = 0;
  for (let index = 0; index < source.length; index += 1) {
    const first = source.charCodeAt(index);
    if (first < 0x80) bytes += 1;
    else if (first < 0x800) bytes += 2;
    else if (first >= 0xd800 && first <= 0xdbff) {
      const second = source.charCodeAt(index + 1);
      if (second >= 0xdc00 && second <= 0xdfff) {
        bytes += 4;
        index += 1;
      } else {
        bytes += 3;
      }
    } else bytes += 3;
    if (bytes > maximum) return null;
  }
  return bytes;
}

/** Turn markdown into elements, remembering recently shown documents. */
export function renderMarkdown(source: string): RenderedDocument {
  const known = cached(source)?.document;
  if (known) return known;
  if (
    markdownSourceBytesAtMost(source, MARKDOWN_RENDER_MAX_SOURCE_BYTES) === null
  ) {
    return {
      element: (
        <p role="status">
          This document is over the 1 MiB in-browser markdown render limit.
        </p>
      ),
      headings: [],
    };
  }
  const document = compileMarkdown(parseMarkdown(source));
  remember(source, { source, document });
  return document;
}

/** The parse of `source`, if it is still remembered. */
export function cachedMarkdownDocument(
  source: string,
): RenderedDocument | null {
  return cached(source)?.document ?? null;
}

/** Remember a parse made elsewhere -- a preview's, made in a worker. */
export function rememberMarkdownDocument(
  source: string,
  document: RenderedDocument,
): void {
  remember(source, { source, document });
}

/** The text a preview read out of `blob`, if it is still remembered. */
export function cachedPreviewText(blob: Blob): string | null {
  return cached(blob)?.source ?? null;
}

export function rememberPreviewText(blob: Blob, text: string): void {
  remember(blob, { source: text, document: null });
}

export function resetMarkdownDocumentCache(): void {
  cache.clear();
  cachedChars = 0;
  warmGeneration += 1;
}

/** Prefetch a warmed document's (immutable) images before it is opened.
 * URLs keep their `?w=&h=`, the exact address the `<img>` will request. */
export function warmMarkdownBlob(blob: Blob): void {
  if (blob.size > MARKDOWN_WARM_MAX_BYTES) return;
  const generation = warmGeneration;
  void blob.text().then((source) => {
    // A reconnect may have replaced the server these URLs belong to.
    if (generation !== warmGeneration) return;
    const urls = new Set(
      source.match(/\/leika-assets\/[\w.-]+(?:\?w=\d+&h=\d+)?/g),
    );
    for (const url of [...urls].slice(0, MARKDOWN_WARM_MAX_ASSETS)) {
      void fetch(url).catch(() => undefined);
    }
  });
}
