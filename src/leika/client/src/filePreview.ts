import { createContext } from "react";

import { randomUuid } from "./utils/randomUuid";
import type {
  GuiPreviewImageMessage,
  GuiPreviewReadyMessage,
  GuiPreviewTextMessage,
} from "./WebsocketMessages";

// The file preview's state, held outside React so the message handler can
// open and update a dialog the way it raises a toast, and the choice of
// viewer for a file.

/** The viewers a preview dialog can put a file in. `markdown` and `prose`
 * hold writing, set in a reading column; `text` is source, data and logs,
 * where a line is a record. */
export type PreviewKind =
  | "markdown"
  | "prose"
  | "text"
  | "image"
  | "video"
  | "audio"
  | "pdf"
  | "unsupported";

/** Decoding larger files to JS strings can multiply retained memory. The Blob
 * remains available through the preview's download control. */
export const FILE_PREVIEW_LEAD_CHARS = 8192;

export const FILE_TEXT_PREVIEW_MAX_BYTES = 16 * 1024 * 1024;

/** Extensions that are text by definition but that the server's `mimetypes`
 * often calls octet-stream. A wrong guess renders mojibake. */
const TEXT_EXTENSIONS = new Set([
  "cfg",
  "conf",
  "csv",
  "diff",
  "ini",
  "log",
  "lock",
  "patch",
  "properties",
  "rst",
  "tex",
  "toml",
  "tsv",
  "txt",
  "yaml",
  "yml",
]);
/** MIME types outside `text/*` whose payload is text. */
const TEXT_MIME_TYPES = new Set([
  "application/javascript",
  "application/json",
  "application/x-ndjson",
  "application/x-sh",
  "application/xml",
  "application/yaml",
]);
const TEXT_MIME_SUFFIXES = ["+json", "+xml", "+yaml"];

/** The viewer a file's name and type call for. The name decides markdown
 * first and text last, so `.md` renders whatever the MIME table says while a
 * declared `text/*` type beats a guess from the name. */
export function previewKindFor(
  mimeType: string,
  filename: string,
): PreviewKind {
  // A leading dot names the file (".gitignore"); it does not extend it.
  const dot = filename.lastIndexOf(".");
  const extension = dot <= 0 ? "" : filename.slice(dot + 1).toLowerCase();
  const type = mimeType.split(";")[0].trim().toLowerCase();

  if (extension === "md" || extension === "markdown") return "markdown";
  if (type === "text/markdown") return "markdown";
  if (type.startsWith("image/")) {
    // SVG can carry script, so it is shown as its source.
    return type === "image/svg+xml" ? "text" : "image";
  }
  if (type.startsWith("video/")) return "video";
  if (type.startsWith("audio/")) return "audio";
  if (type === "application/pdf") return "pdf";
  // `text/plain` is the one textual type that claims no structure: writing.
  if (type === "text/plain" || extension === "txt") return "prose";
  if (
    type.startsWith("text/") ||
    TEXT_MIME_TYPES.has(type) ||
    TEXT_MIME_SUFFIXES.some((suffix) => type.endsWith(suffix)) ||
    TEXT_EXTENSIONS.has(extension)
  )
    return "text";
  return "unsupported";
}

/** A previewed file's bytes, once every part of the transfer has arrived. */
export interface FileContents {
  /** Object URL for the blob, revoked when the preview lets go of it. */
  url: string;
  blob: Blob;
}

interface PreviewTextStream {
  id: string;
  sourceVersion: string | null;
  text: string;
  nextPart: number;
  complete: boolean;
  /** Figures the server has registered, by `previewImageSourceKey`. */
  imageSources?: ReadonlyMap<string, string>;
}

/** One file being previewed. A button press opens it locally with a loading
 * body; the server's first transfer message then supplies the metadata and
 * the contents follow. A script-sent preview opens on its metadata. */
export interface FilePreview {
  /** Stable dialog identity, allocated locally for a preview-button click. */
  id: string;
  /** Null until a button's metadata arrives; absent for a server-opened file. */
  transferId?: string | null;
  filename: string;
  mimeType: string;
  sizeBytes: number;
  /** The file itself, or null while its parts are still arriving. */
  contents: FileContents | null;
  /** Digest of these completed contents, confirmed by the server. */
  cacheKey?: string | null;
  /** Digest announced for a transfer whose bytes have not arrived yet. */
  incomingCacheKey?: string | null;
  /** Bounded first screen, available before the complete file. */
  textLead?: string;
  textStream?: PreviewTextStream;
  /** The preview button that reloads and watches it, or null for a file a
   * script sent. */
  sourceUuid: string | null;
  /** The server's stamp of the source these contents came from, handed back
   * with every watch; null means the source is not watched. */
  sourceVersion: string | null;
}

type CompleteFilePreview = FilePreview & { contents: FileContents };

/** A stable key for display state remembered across preview mounts. */
export function previewMemoryKey(
  preview: Pick<FilePreview, "sourceUuid" | "filename">,
): string {
  return preview.sourceUuid === null
    ? "file-name:" + preview.filename
    : "file-source:" + preview.sourceUuid;
}

/** Figures a streamed document names, resolved before its complete file
 * arrives. Belongs to one text stream, never to a filename. */
export const PreviewImageSourcesContext = createContext<
  { sources?: ReadonlyMap<string, string>; pending: boolean } | undefined
>(undefined);

/** Match Markdown's escaped spaces and Unicode without changing which file
 * a reference names. */
export function previewImageSourceKey(source: string): string {
  return new URL(source, "http://leika.invalid/").href;
}

// One preview at a time: a new file replaces (and revokes) the last.
let current: FilePreview | null = null;
const listeners = new Set<() => void>();
/** The source revision the watcher asks about. A reload held until a scroll
 * ends already counts, or the watcher would fetch it again every tick. */
let watchedVersion: string | null = null;
/** A completed replacement waiting for the reader to stop scrolling. */
let deferredReplacement: CompleteFilePreview | null = null;
let scrollingPreviewId: string | null = null;
/** Sources whose next copy is on the wire, so a watch tick does not ask
 * again (and pull a large, growing file once per tick) before it lands. */
const arriving = new Set<string>();

function announce(): void {
  for (const listener of listeners) listener();
}

/** Put `value` in an insertion-ordered cache as its newest entry, keeping
 * the newest eight. */
function remember<V>(cache: Map<string, V>, key: string, value: V): void {
  cache.delete(key);
  cache.set(key, value);
  while (cache.size > 8) cache.delete(cache.keys().next().value!);
}

function revokeDeferredReplacement(): void {
  if (deferredReplacement !== null) {
    URL.revokeObjectURL(deferredReplacement.contents.url);
    deferredReplacement = null;
  }
}

/** Show completed contents in the preview they belong to, holding them
 * while the reader scrolls one that already shows contents. */
function replaceContents(next: CompleteFilePreview): void {
  revokeDeferredReplacement();
  if (current!.contents !== null && scrollingPreviewId === current!.id) {
    deferredReplacement = next;
  } else {
    if (current!.contents !== null) URL.revokeObjectURL(current!.contents.url);
    current = next;
  }
  announce();
}

/** Let go of everything the current preview holds but itself. */
function releaseCurrent(): void {
  // A transfer cut off mid-flight must not block its file's watch for the
  // rest of the session.
  arriving.clear();
  scrollingPreviewId = null;
  revokeDeferredReplacement();
  if (current?.contents) URL.revokeObjectURL(current.contents.url);
}

/** Show a file, replacing whatever was being shown. */
export function openFilePreview(preview: FilePreview): void {
  releaseCurrent();
  current = preview;
  watchedVersion = preview.sourceVersion;
  announce();
}

/** Close a preview, if it is still the one on screen. A copy the server
 * confirmed is kept for the next press. */
export function closeFilePreview(id: string): void {
  if (current?.id !== id) return;
  const { contents, sourceUuid, filename, sourceVersion, cacheKey } = current;
  if (contents !== null && sourceUuid !== null && cacheKey)
    warmFilePreview(
      sourceUuid,
      filename,
      sourceVersion,
      contents.blob,
      cacheKey,
    );
  releaseCurrent();
  current = null;
  watchedVersion = null;
  announce();
}

/** Open a preview-button press before the server prepares its file, from
 * warm metadata and the last-known first screen when there are any, and the
 * button's label as the name otherwise. */
export function requestFilePreview(
  sourceUuid: string,
  title: string,
): { requestUuid: string; cachedKey: string | null } {
  const warm = warmed.get(sourceUuid);
  const lead = textLeads.get(sourceUuid);
  const contents = warm?.cacheKey
    ? warmedContents(sourceUuid, warm.filename, warm.version)
    : null;
  const id = randomUuid();
  const cachedKey = contents === null ? null : warm!.cacheKey!;
  openFilePreview({
    id,
    transferId: null,
    filename:
      contents !== null
        ? warm!.filename
        : (lead?.filename ?? warm?.filename ?? title),
    mimeType:
      contents !== null
        ? contents.blob.type
        : (lead?.mimeType ?? (warm?.blob.type || "text/plain")),
    sizeBytes: contents?.blob.size ?? lead?.sizeBytes ?? warm?.blob.size ?? 0,
    textLead: lead?.textLead,
    textStream: textStreams.get(sourceUuid),
    contents,
    cacheKey: cachedKey,
    sourceUuid,
    // Only the reply enables watching; the cached copy is still being checked.
    sourceVersion: null,
  });
  return { requestUuid: id, cachedKey };
}

/** A reply belongs to one open request; old replies never reopen a dialog. */
export function receiveFilePreviewReady(message: GuiPreviewReadyMessage): void {
  if (
    current?.sourceUuid !== message.uuid ||
    (message.request_uuid !== null &&
      (current.id !== message.request_uuid || current.transferId !== null))
  )
    return;
  if (message.reused) {
    if (
      current.contents === null ||
      !current.cacheKey ||
      current.cacheKey !== message.cache_key
    )
      return;
    current = {
      ...current,
      transferId: current.id,
      sourceVersion: message.source_version,
    };
    watchedVersion = message.source_version;
  } else {
    current = { ...current, incomingCacheKey: message.cache_key };
  }
  announce();
}

// First screens and streamed text, for a press that comes later. Text is
// bounded apart from the completed-Blob cache; an open reader keeps its
// stream even if the cache lets it go.
type TextLead = Pick<FilePreview, "filename" | "mimeType" | "sizeBytes"> & {
  textLead: string;
};
const textLeads = new Map<string, TextLead>();
const textStreams = new Map<string, PreviewTextStream>();
const TEXT_STREAM_CACHE_CHARS = 2 * 1024 * 1024;

/** Take one part of a source's text stream: kept for a later press, and
 * shown by a preview of that source reading the same stream. A part never
 * reopens a closed popup. */
export function receiveFilePreviewText(message: GuiPreviewTextMessage): void {
  const {
    uuid: sourceUuid,
    stream_uuid: streamId,
    part_index: index,
  } = message;
  const previous =
    current?.sourceUuid === sourceUuid && current.textStream?.id === streamId
      ? current.textStream
      : textStreams.get(sourceUuid);
  const continues = previous?.id === streamId;
  // A click revalidating an unchanged warmed file must not restart its reader.
  if (continues && (previous.complete || index < previous.nextPart)) return;
  if (index !== 0 && (!continues || previous.nextPart !== index)) return;
  const prefix = index === 0 ? "" : previous!.text;
  if (prefix.length + message.text.length > FILE_TEXT_PREVIEW_MAX_BYTES) return;
  const stream: PreviewTextStream = {
    id: streamId,
    sourceVersion: message.source_version,
    text: prefix + message.text,
    nextPart: index + 1,
    complete: message.done,
    imageSources: index === 0 ? undefined : previous!.imageSources,
  };
  remember(textStreams, sourceUuid, stream);
  let chars = 0;
  for (const cached of textStreams.values()) chars += cached.text.length;
  for (const [key, cached] of textStreams) {
    if (chars <= TEXT_STREAM_CACHE_CHARS) break;
    textStreams.delete(key);
    chars -= cached.text.length;
  }

  const lead =
    index === 0
      ? {
          filename: message.filename,
          mimeType: message.mime_type,
          sizeBytes: message.size_bytes,
          textLead: message.text,
        }
      : undefined;
  if (lead !== undefined) remember(textLeads, sourceUuid, lead);

  if (current?.sourceUuid !== sourceUuid) return;
  const pending = current.transferId === null;
  if (!pending && current.textStream?.id !== streamId) return;
  current = { ...current, ...(pending ? lead : {}), textStream: stream };
  announce();
}

/** Resolve an early figure without reparsing or replacing the streamed text. */
export function receiveFilePreviewImage(message: GuiPreviewImageMessage): void {
  const cached = textStreams.get(message.uuid);
  const active =
    current?.sourceUuid === message.uuid ? current.textStream : undefined;
  const previous = active?.id === message.stream_uuid ? active : cached;
  if (previous?.id !== message.stream_uuid) return;
  let key: string;
  try {
    key = previewImageSourceKey(message.source);
  } catch {
    return;
  }
  if (previous.imageSources?.get(key) === message.url) return;
  const stream = {
    ...previous,
    imageSources: new Map(previous.imageSources).set(key, message.url),
  };
  if (cached?.id === stream.id) textStreams.set(message.uuid, stream);
  if (active?.id === stream.id) {
    current = { ...current!, textStream: stream };
    announce();
  }
}

/** Take a first screen from the first part of a transfer that has no text
 * stream, as a file a script sends. */
export function receiveFilePreviewPart(
  transferId: string,
  bytes: Uint8Array,
): void {
  if (
    current === null ||
    (current.transferId ?? current.id) !== transferId ||
    current.textLead !== undefined
  )
    return;
  const kind = previewKindFor(current.mimeType, current.filename);
  if (kind !== "markdown" && kind !== "text" && kind !== "prose") return;
  const lead = bytes.subarray(0, FILE_PREVIEW_LEAD_CHARS);
  current = {
    ...current,
    textLead: new TextDecoder().decode(lead, {
      stream: lead.length < current.sizeBytes,
    }),
  };
  announce();
}

/** A source failed before its transfer began; keep completed files intact. */
export function cancelPendingFilePreview(sourceUuid: string): void {
  if (current?.sourceUuid === sourceUuid && current.transferId === null) {
    closeFilePreview(current.id);
  }
}

/** Attach server metadata to the press still being previewed; a closed or
 * superseded press is never reopened by a late reply. A file a script sent
 * has no button and simply opens. */
export function acceptFilePreview(preview: FilePreview): boolean {
  if (preview.sourceUuid === null) {
    openFilePreview(preview);
    return true;
  }
  if (
    current === null ||
    current.sourceUuid !== preview.sourceUuid ||
    current.transferId !== null
  ) {
    if (preview.contents !== null) URL.revokeObjectURL(preview.contents.url);
    return false;
  }
  // Keep the popup mounted while its provisional title and contents settle.
  const sameFile = current.filename === preview.filename;
  openFilePreview({
    ...preview,
    textLead: sameFile ? current.textLead : undefined,
    textStream: sameFile ? current.textStream : undefined,
    id: current.id,
    transferId: preview.id,
    incomingCacheKey: current.incomingCacheKey,
  });
  return true;
}

/** Fill in the contents of the transfer `id` once they have all arrived; a
 * dismissed preview never reappears. */
export function resolveFilePreview(id: string, contents: FileContents): void {
  if (current === null || (current.transferId ?? current.id) !== id) {
    URL.revokeObjectURL(contents.url);
    return;
  }
  replaceContents({
    ...current,
    contents,
    cacheKey: current.incomingCacheKey,
    incomingCacheKey: undefined,
  });
}

/** A reload for this source has started and not yet landed. */
export function reloadIsOnItsWay(sourceUuid: string): boolean {
  return arriving.has(sourceUuid);
}

/** Note a reload transfer's first message, which arrives ahead of its bytes. */
export function noteReloadStarted(sourceUuid: string): void {
  arriving.add(sourceUuid);
}

/** Unwind a transfer that cannot finish: the watcher may ask again, and only
 * a dialog with no contents yet closes. */
export function abortFilePreviewTransfer(
  transferUuid: string,
  sourceUuid: string | null,
): void {
  if (sourceUuid !== null) arriving.delete(sourceUuid);
  if (
    current !== null &&
    (current.transferId ?? current.id) === transferUuid &&
    current.contents === null
  )
    closeFilePreview(current.id);
}

/** Put a fresher copy (a reload, or a watched file that changed) into the
 * preview of that source, keeping its `id` so the reader keeps their place.
 * A reload for a closed or different preview is dropped. */
export function reloadFilePreview({
  sourceUuid,
  contents,
  ...file
}: Pick<
  FilePreview,
  "filename" | "mimeType" | "sizeBytes" | "sourceVersion"
> & {
  sourceUuid: string;
  contents: FileContents;
}): void {
  arriving.delete(sourceUuid);
  if (current?.sourceUuid !== sourceUuid) {
    URL.revokeObjectURL(contents.url);
    return;
  }
  watchedVersion = file.sourceVersion;
  replaceContents({
    ...current,
    ...file,
    contents,
    cacheKey: current.incomingCacheKey,
    incomingCacheKey: undefined,
  });
}

/** Mark the preview as moving until its scroll frame reports `scrollend`. */
export function beginFilePreviewScroll(id: string): void {
  if (current?.id === id) scrollingPreviewId = id;
}

/** Apply the newest replacement held during one completed scroll gesture. */
export function finishFilePreviewScroll(id: string): void {
  if (scrollingPreviewId !== id) return;
  scrollingPreviewId = null;
  const next = deferredReplacement;
  deferredReplacement = null;
  if (next !== null) replaceContents(next);
}

/** Files that arrived ahead of their press, newest last, as blobs so there is
 * nothing here to revoke. Keyed by source and version, so no stale bytes are
 * borrowed. */
type WarmedFile = {
  filename: string;
  version: string | null;
  blob: Blob;
  cacheKey?: string | null;
};
const warmed = new Map<string, WarmedFile>();

/** Hold a file whose press has not come yet. */
export function warmFilePreview(
  sourceUuid: string,
  filename: string,
  version: string | null,
  blob: Blob,
  cacheKey?: string | null,
): void {
  remember(warmed, sourceUuid, { filename, version, blob, cacheKey });
}

/** Take the warmed copy of exactly this source revision, if there is one. */
export function warmedContents(
  sourceUuid: string | null,
  filename: string,
  version: string | null,
): FileContents | null {
  const entry = sourceUuid === null ? undefined : warmed.get(sourceUuid);
  if (entry?.filename !== filename || entry.version !== version) return null;
  warmed.delete(sourceUuid!);
  return { blob: entry.blob, url: URL.createObjectURL(entry.blob) };
}

/** Ask once for an enabled preview button's file when it scrolls into view.
 * Returns the cleanup. */
export function observePreviewWarming(
  enabled: boolean,
  node: Element | null,
  uuid: string,
  send: (message: { type: "GuiPreviewWarmMessage"; uuid: string }) => void,
): () => void {
  if (!enabled || node === null) return () => {};
  const observer = new IntersectionObserver((entries) => {
    if (!entries.some((entry) => entry.isIntersecting)) return;
    observer.disconnect();
    send({ type: "GuiPreviewWarmMessage", uuid });
  });
  observer.observe(node);
  return () => observer.disconnect();
}

/** Clear every resource owned by the current server connection. */
export function resetFilePreviewState(): void {
  if (current !== null) closeFilePreview(current.id);
  textLeads.clear();
  textStreams.clear();
  arriving.clear();
  warmed.clear();
}

/** The `useSyncExternalStore` half of the above. */
export const filePreviewStore = {
  subscribe(listener: () => void): () => void {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },
  snapshot: (): FilePreview | null => current,
  /** The source revision to watch, which runs ahead of the one shown while a
   * reload waits for a scroll to end. */
  watchedVersion: (): string | null => watchedVersion,
};

/** A byte count as a person would say it. */
export function formatBytes(count: number): string {
  if (count < 1024) return `${count} B`;
  const units = ["KiB", "MiB", "GiB", "TiB"];
  let size = count / 1024;
  let unit = 0;
  while (size >= 1024 && unit < units.length - 1) {
    size /= 1024;
    unit += 1;
  }
  return `${size.toFixed(1)} ${units[unit]}`;
}
