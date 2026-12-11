import * as React from "react";
import { flushSync } from "react-dom";

import { parseMarkdown } from "../markdown";
import MarkdownPreviewWorker from "../markdownPreviewWorker?worker&inline";
import {
  MARKDOWN_PATCH_BLOCKS,
  type MarkdownPatch,
} from "../progressiveMarkdown";
import {
  patchDocument,
  recallMarkdown,
  rememberMarkdown,
  type RenderedDocument,
} from "./markdownDocument";

type KeyedDocument = { key: string; document: RenderedDocument };

/** A preview's document as its text streams in: the first screen parsed at
 * once, then one worker extending one block tree, so unchanged blocks keep
 * their DOM. A complete prepared document is remembered for reopening. */
export function usePreviewMarkdown(
  source: string | null,
  lead: string | null,
  key: string,
  complete: boolean,
  images: boolean,
) {
  const cached = React.useMemo(
    () =>
      source !== null && complete && images
        ? (recallMarkdown(source)?.document ?? null)
        : null,
    [source, complete, images],
  );
  const hasCached = cached !== null;

  // A reopened document still costs DOM work, so the one the preview opened
  // with mounts a batch per frame. A refresh shows its whole replacement.
  const openedWith = React.useRef(cached);
  const [mountedCount, setMountedCount] = React.useState(MARKDOWN_PATCH_BLOCKS);
  const mounting =
    cached !== null &&
    cached === openedWith.current &&
    mountedCount < cached.blocks.length;
  React.useEffect(() => {
    if (!mounting) return;
    const frame = requestAnimationFrame(() =>
      setMountedCount((count) => count + MARKDOWN_PATCH_BLOCKS),
    );
    return () => cancelAnimationFrame(frame);
  }, [mounting, mountedCount]);
  const mounted = React.useMemo(
    () =>
      cached !== null && mounting
        ? { ...cached, blocks: cached.blocks.slice(0, mountedCount) }
        : cached,
    [cached, mounting, mountedCount],
  );
  // An anchor may name a block not mounted yet: mount the rest before the
  // click is followed.
  const finishMounting = React.useCallback(() => {
    if (mounting) flushSync(() => setMountedCount(Infinity));
  }, [mounting]);

  // The last complete document shown for this key, kept while a refresh
  // rebuilds it so a partial parse cannot shrink the reader's scroll range.
  const held = React.useRef<KeyedDocument | null>(null);
  if (cached !== null) held.current = { key, document: cached };
  const seed = React.useMemo(
    () =>
      lead === null || hasCached
        ? null
        : patchDocument(null, parseMarkdown(lead)),
    [lead, hasCached],
  );
  // The seed only starts a worker's tree; stream updates must not restart it.
  const seedRef = React.useRef(seed);
  seedRef.current = seed;

  const [built, setBuilt] = React.useState<KeyedDocument | null>(null);
  const [failed, setFailed] = React.useState(false);
  const worker = React.useRef<Worker | null>(null);
  const hasSource = source !== null;
  React.useEffect(() => {
    setFailed(false);
    if (!hasSource || hasCached) return;
    let document = seedRef.current;
    let active = true;
    let frame = 0;
    const replacing = held.current?.key === key;
    let instance: Worker | undefined;
    const fail = () => {
      if (active) setFailed(true);
      instance?.terminate();
    };
    try {
      instance = new MarkdownPreviewWorker();
      worker.current = instance;
      instance.onerror = fail;
      instance.onmessage = ({
        data,
      }: MessageEvent<MarkdownPatch | { error: true }>) => {
        if (!active) return;
        if ("error" in data) return fail();
        let next: RenderedDocument;
        try {
          next = patchDocument(document, data);
        } catch {
          return fail();
        }
        document = next;
        if (data.source !== undefined)
          rememberMarkdown(data.source, data.source, next);
        if (replacing && !data.complete) {
          frame = requestAnimationFrame(() =>
            instance?.postMessage({ type: "next" }),
          );
        } else {
          React.startTransition(() => setBuilt({ key, document: next }));
        }
      };
    } catch {
      fail();
    }
    return () => {
      active = false;
      cancelAnimationFrame(frame);
      instance?.terminate();
      if (worker.current === instance) worker.current = null;
    };
  }, [key, hasSource, hasCached]);

  React.useEffect(() => {
    if (source === null) return;
    worker.current?.postMessage({ type: "source", source, complete, images });
  }, [source, complete, images, key]);

  // The worker sends its next DOM batch only once this one has committed.
  React.useEffect(() => {
    if (built?.key !== key) return;
    const instance = worker.current;
    const frame = requestAnimationFrame(() =>
      instance?.postMessage({ type: "next" }),
    );
    return () => cancelAnimationFrame(frame);
  }, [built, key]);

  const document =
    mounted ??
    (built?.key === key
      ? built.document
      : held.current?.key === key
        ? held.current.document
        : seed);
  return { document, failed, finishMounting };
}
