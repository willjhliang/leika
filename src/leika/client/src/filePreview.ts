import { randomUuid } from "./utils/randomUuid";
import type {
  GuiPreviewReadyMessage,
  GuiPreviewImageMessage,
} from "./WebsocketMessages";
import { previewImageSourceKey } from "./previewImageSources";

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

export function fileTextPreviewAllowed(sizeBytes: number): boolean {
  return sizeBytes <= FILE_TEXT_PREVIEW_MAX_BYTES;
}

/** Whether a viewer holds writing, which gets the window's full height. */
export function isReadingKind(kind: PreviewKind): boolean {
  return kind === "markdown" || kind === "prose";
}

/** Whether a viewer holds media with a size of its own, which the popup
 * takes; anything else (PDFs included) gets a fixed frame. */
export function isMediaKind(kind: PreviewKind): boolean {
  return kind === "image" || kind === "video" || kind === "audio";
}

/** Extensions that are text by definition but that the server's
 * `mimetypes` often calls octet-stream. A wrong guess renders mojibake. */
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
const TEXT_MIME_SUFFIXES = ["+json", "+xml", "+yaml"];
const TEXT_MIME_TYPES = new Set([
  "application/javascript",
  "application/json",
  "application/x-ndjson",
  "application/x-sh",
  "application/xml",
  "application/yaml",
]);

function extensionOf(filename: string): string {
  const dot = filename.lastIndexOf(".");
  // A leading dot names the file (".gitignore"), it does not extend it.
  if (dot <= 0) return "";
  return filename.slice(dot + 1).toLowerCase();
}

/** The viewer a file's name and type call for. The name decides markdown
 * first and text last, so `.md` renders whatever the MIME table says while a
 * declared `text/*` type beats a guess from the name. */
export function previewKindFor(
  mimeType: string,
  filename: string,
): PreviewKind {
  const extension = extensionOf(filename);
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

  if (type.startsWith("text/")) return "text";
  if (TEXT_MIME_TYPES.has(type)) return "text";
  if (TEXT_MIME_SUFFIXES.some((suffix) => type.endsWith(suffix))) return "text";
  if (TEXT_EXTENSIONS.has(extension)) return "text";

  return "unsupported";
}

/** A previewed file's bytes, once every part of the transfer has arrived. */
export interface FileContents {
  /** Object URL for the assembled blob. Revoked when the dialog closes. */
  url: string;
  blob: Blob;
}

interface PreviewTextStream {
  id: string;
  sourceVersion: string | null;
  text: string;
  nextPart: number;
  complete: boolean;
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
  /** The preview button reloads and watches address, or null for a file a
   * script sent. */
  sourceUuid: string | null;
  /** The server's stamp of the source these contents came from, handed back
   * with every watch; null means the source is not watched. */
  sourceVersion: string | null;
}

interface FilePreviewReload {
  sourceUuid: string;
  filename: string;
  mimeType: string;
  sizeBytes: number;
  contents: FileContents;
  sourceVersion: string | null;
}

/** A preview whose transfer has finished and whose URL has one owner. */
type CompleteFilePreview = Omit<FilePreview, "contents"> & {
  contents: FileContents;
};

/** A stable key for display state remembered across preview mounts. */
export function previewMemoryKey(
  preview: Pick<FilePreview, "sourceUuid" | "filename">,
): string {
  return preview.sourceUuid === null
    ? "file-name:" + preview.filename
    : "file-source:" + preview.sourceUuid;
}

// One preview at a time: a new file replaces (and revokes) the last.
let current: FilePreview | null = null;
const listeners = new Set<() => void>();

/** The revision the watcher compares against: usually the one on screen,
 * but a reload held until a scroll gesture ends already counts, or the
 * watcher would fetch the same new file every tick meanwhile. */
type FilePreviewWatchTarget = Pick<FilePreview, "sourceUuid" | "sourceVersion">;
let watchTarget: FilePreviewWatchTarget | null = null;

/** A completed replacement waiting for the reader to stop scrolling. */
let deferredReplacement: CompleteFilePreview | null = null;

let scrollingPreviewId: string | null = null;

function releaseFileContents(contents: FileContents): void {
  URL.revokeObjectURL(contents.url);
}

function announce(): void {
  for (const listener of listeners) listener();
}

function setWatchTarget(
  sourceUuid: string | null,
  sourceVersion: string | null,
): void {
  if (
    watchTarget?.sourceUuid === sourceUuid &&
    watchTarget.sourceVersion === sourceVersion
  ) {
    return;
  }
  watchTarget = { sourceUuid, sourceVersion };
}

function revokeDeferredReplacement(): void {
  if (deferredReplacement !== null) {
    releaseFileContents(deferredReplacement.contents);
    deferredReplacement = null;
  }
}

function discardDeferredReplacement(): void {
  scrollingPreviewId = null;
  revokeDeferredReplacement();
}

function applyReplacement(replacement: CompleteFilePreview): void {
  if (current === null || current.id !== replacement.id) {
    releaseFileContents(replacement.contents);
    return;
  }
  if (current.contents !== null) {
    releaseFileContents(current.contents);
  }
  current = replacement;
  announce();
}

/** Show a file, closing whatever was being shown. */
export function openFilePreview(preview: FilePreview): void {
  if (current?.contents != null) releaseFileContents(current.contents);
  discardDeferredReplacement();
  // A transfer for the replaced file that dies mid-flight must not block that
  // file's watch for the rest of the session.
  arriving.clear();
  current = preview;
  setWatchTarget(preview.sourceUuid, preview.sourceVersion);
  announce();
}

/** Open a preview-button press before the server prepares its file, from
 * warm metadata and the last-known first screen when there are any, and the
 * button's label as the name otherwise. */
export function requestFilePreview(
  sourceUuid: string,
  title: string,
): {
  requestUuid: string;
  cachedKey: string | null;
} {
  const warm = warmed.get(sourceUuid);
  const lead = textLeads.get(sourceUuid);
  const contents = warm?.cacheKey
    ? warmedContents(sourceUuid, warm.filename, warm.version)
    : null;
  const id = randomUuid();
  const cachedKey = contents === null ? null : (warm?.cacheKey ?? null);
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
      current.cacheKey == null ||
      current.cacheKey !== message.cache_key
    )
      return;
    current = {
      ...current,
      transferId: current.id,
      sourceVersion: message.source_version,
    };
    setWatchTarget(current.sourceUuid, current.sourceVersion);
  } else {
    current = { ...current, incomingCacheKey: message.cache_key };
  }
  announce();
}

type TextLead = Pick<FilePreview, "filename" | "mimeType" | "sizeBytes"> & {
  textLead: string;
};
const textLeads = new Map<string, TextLead>();

/** Cache a small first screen; late warming must never reopen a closed popup. */
export function receiveFilePreviewText(
  sourceUuid: string,
  lead: TextLead,
): void {
  const bounded = {
    ...lead,
    textLead: lead.textLead.slice(0, FILE_PREVIEW_LEAD_CHARS),
  };
  textLeads.delete(sourceUuid);
  textLeads.set(sourceUuid, bounded);
  while (textLeads.size > 8) textLeads.delete(textLeads.keys().next().value!);
  if (current?.sourceUuid !== sourceUuid || current.transferId !== null) return;
  current = { ...current, ...bounded };
  announce();
}

// Keep warmed text bounded independently of the completed-Blob cache. An
// open reader owns its stream even if cache pressure evicts that entry.
const TEXT_STREAM_CACHE_CHARS = 2 * 1024 * 1024;
const textStreams = new Map<string, PreviewTextStream>();
let cachedTextChars = 0;

/** Resolve early figures without reparsing or replacing the streamed text. */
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
  const imageSources = new Map(previous.imageSources);
  imageSources.set(key, message.url);
  const stream = { ...previous, imageSources };
  if (cached?.id === stream.id) textStreams.set(message.uuid, stream);
  if (current?.sourceUuid === message.uuid && active?.id === stream.id) {
    current = { ...current, textStream: stream };
    announce();
  }
}

export function receiveFilePreviewTextPart(
  sourceUuid: string,
  lead: TextLead,
  part: {
    streamId: string;
    sourceVersion: string | null;
    index: number;
    done: boolean;
  },
): void {
  if (lead.textLead.length > 32 * 1024) return;
  const cached = textStreams.get(sourceUuid);
  const previous =
    current?.sourceUuid === sourceUuid &&
    current.textStream?.id === part.streamId
      ? current.textStream
      : cached;
  // A click revalidating an unchanged warmed file must not restart its reader.
  if (
    previous?.id === part.streamId &&
    (previous.complete || part.index < previous.nextPart)
  )
    return;
  if (
    part.index !== 0 &&
    (previous?.id !== part.streamId || previous.nextPart !== part.index)
  )
    return;
  const prefix = part.index === 0 ? "" : previous!.text;
  if (prefix.length + lead.textLead.length > FILE_TEXT_PREVIEW_MAX_BYTES)
    return;
  const stream: PreviewTextStream = {
    id: part.streamId,
    sourceVersion: part.sourceVersion,
    text: prefix + lead.textLead,
    nextPart: part.index + 1,
    complete: part.done,
    imageSources: part.index === 0 ? undefined : previous?.imageSources,
  };
  if (cached !== undefined) cachedTextChars -= cached.text.length;
  textStreams.delete(sourceUuid);
  textStreams.set(sourceUuid, stream);
  cachedTextChars += stream.text.length;
  while (textStreams.size > 8 || cachedTextChars > TEXT_STREAM_CACHE_CHARS) {
    const oldest = textStreams.keys().next().value!;
    cachedTextChars -= textStreams.get(oldest)!.text.length;
    textStreams.delete(oldest);
  }
  if (part.index === 0) receiveFilePreviewText(sourceUuid, lead);
  if (
    current?.sourceUuid !== sourceUuid ||
    (current.transferId !== null && current.textStream?.id !== part.streamId)
  )
    return;
  current = { ...current, textStream: stream };
  announce();
}

/** Use the first validated transfer chunk even for script-initiated previews. */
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

/** Attach server metadata to the click that is still being previewed.
 * A closed or superseded button preview must not be reopened by a late reply.
 * Unsolicited script previews have no source button and keep their usual path.
 */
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
    if (preview.contents !== null) releaseFileContents(preview.contents);
    return false;
  }
  // Keep the popup mounted while its provisional title and contents settle.
  openFilePreview({
    ...preview,
    textLead:
      current.filename === preview.filename ? current.textLead : undefined,
    textStream:
      current.filename === preview.filename ? current.textStream : undefined,
    id: current.id,
    transferId: preview.id,
    incomingCacheKey: current.incomingCacheKey,
  });
  return true;
}

/** Fill in the contents of the preview `id` once they have all arrived; a
 * dismissed preview never reappears. Contents replacing warmed ones wait for
 * an active scroll gesture to end. */
export function resolveFilePreview(id: string, contents: FileContents): void {
  if (current === null || (current.transferId ?? current.id) !== id) {
    releaseFileContents(contents);
    return;
  }
  const next: CompleteFilePreview = {
    ...current,
    contents,
    cacheKey: current.incomingCacheKey,
    incomingCacheKey: undefined,
  };
  if (current.contents !== null && scrollingPreviewId === current.id) {
    revokeDeferredReplacement();
    deferredReplacement = next;
    return;
  }

  revokeDeferredReplacement();
  applyReplacement(next);
}

// Sources whose next copy is on the wire, so a watch tick does not ask again
// (and pull a large, growing file once per tick) before it lands.
const arriving = new Set<string>();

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
    current === null ||
    (current.transferId ?? current.id) !== transferUuid ||
    current.contents !== null
  ) {
    return;
  }
  current = null;
  watchTarget = null;
  announce();
}

/** Put a fresher copy (a reload, or a watched file that changed) into the
 * preview showing that source, keeping its `id` so the reader keeps their
 * place. A reload for a closed or different preview is dropped. */
export function reloadFilePreview({
  sourceUuid,
  filename,
  mimeType,
  sizeBytes,
  contents,
  sourceVersion,
}: FilePreviewReload): void {
  arriving.delete(sourceUuid);
  if (current === null || current.sourceUuid !== sourceUuid) {
    releaseFileContents(contents);
    return;
  }
  const next: CompleteFilePreview = {
    ...current,
    filename,
    mimeType,
    sizeBytes,
    contents,
    sourceVersion,
    cacheKey: current.incomingCacheKey,
    incomingCacheKey: undefined,
  };
  setWatchTarget(sourceUuid, sourceVersion);

  if (scrollingPreviewId === current.id) {
    // Only the newest copy is held; the displayed URL stays valid meanwhile.
    revokeDeferredReplacement();
    deferredReplacement = next;
    // The visible snapshot is unchanged, but the watch snapshot moved on.
    announce();
    return;
  }

  revokeDeferredReplacement();
  applyReplacement(next);
}

/** Mark the preview as moving until its scroll frame reports `scrollend`. */
export function beginFilePreviewScroll(id: string): void {
  if (current === null || current.id !== id) return;
  scrollingPreviewId = id;
}

/** Apply the newest replacement held during one completed scroll gesture. */
export function finishFilePreviewScroll(id: string): void {
  if (scrollingPreviewId !== id) return;
  scrollingPreviewId = null;

  const next = deferredReplacement;
  deferredReplacement = null;
  if (next !== null) applyReplacement(next);
}

/** Files that arrived ahead of their press, newest last, as blobs so there is
 * nothing here to revoke. Keyed by source and version, so no stale bytes are
 * borrowed. */
const WARMED_LIMIT = 8;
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
  warmed.delete(sourceUuid);
  warmed.set(sourceUuid, { filename, version, blob, cacheKey });
  if (warmed.size > WARMED_LIMIT) warmed.delete(warmed.keys().next().value!);
}

/** Return only the exact source revision the upcoming press announced. */
export function warmedContents(
  sourceUuid: string | null,
  filename: string,
  version: string | null,
): FileContents | null {
  if (sourceUuid === null) return null;
  const entry = warmed.get(sourceUuid);
  if (
    entry === undefined ||
    entry.filename !== filename ||
    entry.version !== version
  ) {
    return null;
  }
  warmed.delete(sourceUuid);
  return { blob: entry.blob, url: URL.createObjectURL(entry.blob) };
}

/** Clear every resource owned by the current server connection. */
export function resetFilePreviewState(): void {
  textLeads.clear();
  textStreams.clear();
  cachedTextChars = 0;
  arriving.clear();
  warmed.clear();
  discardDeferredReplacement();
  watchTarget = null;
  if (current === null) return;
  if (current.contents !== null) releaseFileContents(current.contents);
  current = null;
  announce();
}

/** Close a preview, if it is still the one on screen. */
export function closeFilePreview(id: string): void {
  if (current === null || current.id !== id) return;
  arriving.clear();
  discardDeferredReplacement();
  watchTarget = null;
  const { contents, sourceUuid, filename, sourceVersion, cacheKey } = current;
  if (contents !== null) {
    releaseFileContents(contents);
    // A copy the server confirmed is kept for the next press.
    if (sourceUuid !== null && cacheKey) {
      warmFilePreview(
        sourceUuid,
        filename,
        sourceVersion,
        contents.blob,
        cacheKey,
      );
    }
  }
  current = null;
  announce();
}

/** The `useSyncExternalStore` half of the above. */
export const filePreviewStore = {
  subscribe(listener: () => void): () => void {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },
  snapshot(): FilePreview | null {
    return current;
  },
};

/** The latest source revision, including a reload held off screen. */
export const filePreviewWatchStore = {
  subscribe: filePreviewStore.subscribe,
  snapshot(): FilePreviewWatchTarget | null {
    return watchTarget;
  },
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
