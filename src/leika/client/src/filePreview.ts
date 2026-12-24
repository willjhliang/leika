import { createContext } from "react";

import { persisted, tabStorage } from "./utils/persisted";
import { randomUuid } from "./utils/randomUuid";
import type {
  GuiPreviewImageMessage,
  GuiPreviewReadyMessage,
  GuiPreviewTextMessage,
} from "./WebsocketMessages";

// The file preview's state, held outside React so the message handler can
// open and update a dialog the way it raises a toast.

/** The viewers a preview dialog can put a document in: `markdown` and
 * `prose` are writing, set in a reading column, and `html` a page. Any other
 * file is `unsupported`, a card offering its download. */
export type PreviewKind = "markdown" | "prose" | "html" | "pdf" | "unsupported";

/** Decoding larger files to JS strings can multiply retained memory. The Blob
 * remains available through the preview's download control. */
export const FILE_PREVIEW_LEAD_CHARS = 8192;

export const FILE_TEXT_PREVIEW_MAX_BYTES = 16 * 1024 * 1024;

/** The name decides before the type, so `.md` renders whatever the MIME table
 * says. */
export function previewKindFor(
  mimeType: string,
  filename: string,
): PreviewKind {
  // A leading dot names the file (".gitignore"); it does not extend it.
  const dot = filename.lastIndexOf(".");
  const extension = dot <= 0 ? "" : filename.slice(dot + 1).toLowerCase();
  const type = mimeType.split(";")[0].trim().toLowerCase();

  if (extension === "md" || extension === "markdown") return "markdown";
  if (extension === "html" || extension === "htm") return "html";
  if (extension === "pdf") return "pdf";
  if (extension === "txt") return "prose";
  if (type === "text/markdown") return "markdown";
  if (type === "text/html") return "html";
  if (type === "application/pdf") return "pdf";
  // `text/plain` is the one textual type that claims no structure: writing.
  if (type === "text/plain") return "prose";
  return "unsupported";
}

/** What a previewed page runs before its own markup. References resolve
 * against the page rather than Leika's address, so `#section` scrolls the
 * page and a relative path, with no file beside it to name, loads nothing;
 * any other link opens in a new tab rather than inside the preview. */
const PAGE_PRELUDE =
  '<base href="about:srcdoc"><script>addEventListener("click",(event)=>{' +
  'const link=event.target.closest?.("a[href]");' +
  'if(link&&!link.getAttribute("href").startsWith("#"))' +
  'link.setAttribute("target","_blank")},true)</script>';

/** A page's source as its preview frame loads it: the prelude goes after any
 * doctype, which keeps the page out of quirks mode. */
export function previewPageSource(source: string): string {
  // Each comment ends at its first `-->`, so a miss cannot backtrack long.
  const doctype = /^\s*(?:<!--(?:(?!-->)[\s\S])*-->\s*)*<!doctype[^>]*>/i.exec(
    source,
  );
  const at = doctype?.[0].length ?? 0;
  return source.slice(0, at) + PAGE_PRELUDE + source.slice(at);
}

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

/** One file being previewed. A button press opens it locally; the server's
 * transfer then supplies the metadata and the contents. */
export interface FilePreview {
  /** Stable dialog identity, allocated locally for a preview-button click. */
  id: string;
  /** Null until a button's metadata arrives; absent for a server-opened file. */
  transferId?: string | null;
  filename: string;
  mimeType: string;
  sizeBytes: number;
  /** Null while its parts are still arriving. */
  contents: FileContents | null;
  /** Digest of these contents, confirmed by the server. */
  cacheKey?: string | null;
  /** Digest announced for a transfer whose bytes have not arrived yet. */
  incomingCacheKey?: string | null;
  /** Bounded first screen, available before the complete file. */
  textLead?: string;
  textStream?: PreviewTextStream;
  /** The preview button that reloads and watches it; null if a script sent it. */
  sourceUuid: string | null;
  /** The server's stamp of the source these contents came from; null means
   * the source is not watched. */
  sourceVersion: string | null;
}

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
/** A reload held until a scroll ends already counts, or the watcher would
 * fetch it again every tick. */
let watchedVersion: string | null = null;
/** A completed replacement waiting for the reader to stop scrolling. */
let deferredReplacement: FilePreview | null = null;
let scrollingPreviewId: string | null = null;
/** Sources whose next copy is on the wire, so a watch tick does not pull a
 * large, growing file again before it lands. */
const arriving = new Set<string>();
/** A button's preview waiting for a file no open connection was asked for:
 * a press a closed connection left waiting, or a preview a page reload
 * reopened. */
let stranded: string | null = null;

/** The button preview this tab has open, so a page reload, as when a phone
 * discards a backgrounded tab, opens it again where the reader was. A
 * script's file has no button to ask for it again, so it is not kept. */
interface OpenPreview {
  sourceUuid: string;
  filename: string;
  mimeType: string;
  /** Where the reader's last scroll stopped. */
  place: number;
}
const openHere = persisted<OpenPreview | null>(
  "leika.open-preview",
  (stored) => {
    const { sourceUuid, filename, mimeType, place } = Object(stored);
    const named = [sourceUuid, filename, mimeType].every(
      (value) => typeof value === "string",
    );
    return named && Number.isFinite(place) && place >= 0
      ? { sourceUuid, filename, mimeType, place }
      : null;
  },
  tabStorage(),
);

/** What a preview button's source left for a later press. */
interface SourceMemory {
  lead?: Pick<FilePreview, "filename" | "mimeType" | "sizeBytes" | "textLead">;
  stream?: PreviewTextStream;
  /** A blob, so there is nothing to revoke; consumed by the press it serves. */
  warm?: Pick<FilePreview, "filename" | "sourceVersion" | "cacheKey"> & {
    blob: Blob;
  };
}
/** By source uuid, newest last. */
const sources = new Map<string, SourceMemory>();
/** Stream text is bounded apart from the files; an open reader keeps its
 * stream even once it is dropped here. */
const SOURCE_TEXT_CHARS = 2 * 1024 * 1024;

function announce(): void {
  for (const listener of listeners) listener();
}

function update(changes: Partial<FilePreview>): void {
  current = { ...current!, ...changes };
  announce();
}

function release(contents: FileContents | null | undefined): void {
  if (contents) URL.revokeObjectURL(contents.url);
}

function previewOfTransfer(id: string): FilePreview | null {
  return (current?.transferId ?? current?.id) === id ? current : null;
}

/** Merge `changes` into what `sourceUuid` left, keeping the eight sources
 * touched last and dropping the oldest streams past the text bound. */
function remember(sourceUuid: string, changes: SourceMemory): void {
  const memory = Object.assign(sources.get(sourceUuid) ?? {}, changes);
  sources.delete(sourceUuid);
  sources.set(sourceUuid, memory);
  while (sources.size > 8) sources.delete(sources.keys().next().value!);
  let chars = 0;
  for (const kept of sources.values()) chars += kept.stream?.text.length ?? 0;
  for (const kept of sources.values()) {
    if (chars <= SOURCE_TEXT_CHARS) break;
    chars -= kept.stream?.text.length ?? 0;
    kept.stream = undefined;
  }
}

function display(preview: FilePreview | null): void {
  // A transfer cut off mid-flight must not block its file's watch for the
  // rest of the session.
  arriving.clear();
  scrollingPreviewId = null;
  release(deferredReplacement?.contents);
  deferredReplacement = null;
  release(current?.contents);
  current = preview;
  watchedVersion = preview?.sourceVersion ?? null;
  const kept = openHere.get();
  openHere.set(
    preview === null || preview.sourceUuid === null
      ? null
      : {
          sourceUuid: preview.sourceUuid,
          filename: preview.filename,
          mimeType: preview.mimeType,
          place: kept?.sourceUuid === preview.sourceUuid ? kept.place : 0,
        },
  );
  announce();
}

/** Complete the current preview with the bytes its announced digest names,
 * holding them while the reader scrolls one that already shows contents. */
function fill(file: Partial<FilePreview> & { contents: FileContents }): void {
  const next = {
    ...current!,
    ...file,
    cacheKey: current!.incomingCacheKey,
    incomingCacheKey: undefined,
  };
  if (current!.contents !== null && scrollingPreviewId === current!.id) {
    release(deferredReplacement?.contents);
    deferredReplacement = next;
  } else {
    release(current!.contents);
    current = next;
  }
  announce();
}

export function openFilePreview(preview: FilePreview): void {
  display(preview);
}

/** A copy the server confirmed is kept for the next press. */
export function closeFilePreview(id: string): void {
  if (current?.id !== id) return;
  const { contents, sourceUuid, filename, sourceVersion, cacheKey } = current;
  if (contents !== null && sourceUuid !== null && cacheKey) {
    const warm = { filename, sourceVersion, blob: contents.blob, cacheKey };
    remember(sourceUuid, { warm });
  }
  display(null);
}

/** Open a preview-button press before the server prepares its file, named
 * from what its source left behind, or else the name and type the button
 * announced, or else its label. */
export function requestFilePreview(
  sourceUuid: string,
  label: string,
  announced?: { filename: string | null; mimeType: string | null },
): { requestUuid: string; cachedKey: string | null } {
  const { lead, stream, warm } = sources.get(sourceUuid) ?? {};
  // Only a copy the server once confirmed is shown before its reply.
  const cachedKey = warm?.cacheKey || null;
  const contents =
    cachedKey === null
      ? null
      : warmedContents(sourceUuid, warm!.filename, warm!.sourceVersion);
  const file =
    lead !== undefined && contents === null
      ? lead
      : {
          filename: warm?.filename ?? announced?.filename ?? label,
          mimeType:
            contents?.blob.type ??
            (warm?.blob.type || announced?.mimeType || "text/plain"),
          sizeBytes: warm?.blob.size ?? 0,
        };
  const requestUuid = randomUuid();
  openFilePreview({
    ...file,
    id: requestUuid,
    transferId: null,
    textLead: lead?.textLead,
    textStream: stream,
    contents,
    cacheKey: cachedKey,
    sourceUuid,
    // Only the reply enables watching; the cached copy is still being checked.
    sourceVersion: null,
  });
  return { requestUuid, cachedKey };
}

/** A reply belongs to one open request; old replies never reopen a dialog. */
export function receiveFilePreviewReady(message: GuiPreviewReadyMessage): void {
  const { request_uuid: requestUuid, cache_key: cacheKey } = message;
  if (
    current?.sourceUuid !== message.uuid ||
    (requestUuid !== null &&
      (current.id !== requestUuid || current.transferId !== null))
  )
    return;
  if (!message.reused) {
    update({ incomingCacheKey: cacheKey });
  } else if (current.contents && cacheKey && current.cacheKey === cacheKey) {
    watchedVersion = message.source_version;
    update({ transferId: current.id, sourceVersion: message.source_version });
  }
}

/** Keep one part of a source's text stream for a later press, and show it in
 * a preview reading that stream. A part never reopens a closed popup. */
export function receiveFilePreviewText(message: GuiPreviewTextMessage): void {
  const { uuid, stream_uuid: streamId, part_index: index } = message;
  const known =
    current?.sourceUuid === uuid && current.textStream?.id === streamId
      ? current.textStream
      : sources.get(uuid)?.stream;
  const previous = known?.id === streamId ? known : undefined;
  // A click revalidating an unchanged warmed file must not restart its reader.
  if (previous?.complete || index !== (previous?.nextPart ?? 0)) return;
  const stream: PreviewTextStream = {
    id: streamId,
    sourceVersion: message.source_version,
    text: (previous?.text ?? "") + message.text,
    nextPart: index + 1,
    complete: message.done,
    imageSources: previous?.imageSources,
  };
  if (stream.text.length > FILE_TEXT_PREVIEW_MAX_BYTES) return;
  const lead =
    index === 0
      ? {
          filename: message.filename,
          mimeType: message.mime_type,
          sizeBytes: message.size_bytes,
          textLead: message.text,
        }
      : undefined;
  remember(uuid, lead === undefined ? { stream } : { stream, lead });
  if (current?.sourceUuid !== uuid) return;
  // A press still waiting for its metadata takes the stream's.
  const pending = current.transferId === null;
  if (pending || current.textStream?.id === streamId)
    update({ ...(pending ? lead : undefined), textStream: stream });
}

/** Resolve an early figure without reparsing or replacing the streamed text. */
export function receiveFilePreviewImage(message: GuiPreviewImageMessage): void {
  const memory = sources.get(message.uuid);
  const active =
    current?.sourceUuid === message.uuid ? current.textStream : undefined;
  const previous = active?.id === message.stream_uuid ? active : memory?.stream;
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
  if (memory?.stream?.id === stream.id) memory.stream = stream;
  if (active?.id === stream.id) update({ textStream: stream });
}

/** Take a first screen from a transfer that has no text stream. */
export function receiveFilePreviewPart(
  transferId: string,
  bytes: Uint8Array,
): void {
  const preview = previewOfTransfer(transferId);
  if (preview === null || preview.textLead !== undefined) return;
  const kind = previewKindFor(preview.mimeType, preview.filename);
  if (kind !== "markdown" && kind !== "prose") return;
  const lead = bytes.subarray(0, FILE_PREVIEW_LEAD_CHARS);
  const stream = lead.length < preview.sizeBytes;
  update({ textLead: new TextDecoder().decode(lead, { stream }) });
}

/** A source failed before its transfer began; keep completed files intact. */
export function cancelPendingFilePreview(sourceUuid: string): void {
  if (current?.sourceUuid === sourceUuid && current.transferId === null)
    closeFilePreview(current.id);
}

/** Attach server metadata to the press still being previewed; a late reply
 * never reopens a closed or superseded press. A script's file just opens. */
export function acceptFilePreview(preview: FilePreview): boolean {
  if (preview.sourceUuid === null) {
    openFilePreview(preview);
    return true;
  }
  if (
    current?.sourceUuid !== preview.sourceUuid ||
    current.transferId !== null
  ) {
    release(preview.contents);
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

/** A dismissed preview never reappears. */
export function resolveFilePreview(id: string, contents: FileContents): void {
  if (previewOfTransfer(id) === null) release(contents);
  else fill({ contents });
}

export function reloadIsOnItsWay(sourceUuid: string): boolean {
  return arriving.has(sourceUuid);
}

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
  const preview =
    previewOfTransfer(transferUuid) ??
    (sourceUuid !== null && current?.sourceUuid === sourceUuid
      ? current
      : null);
  if (preview?.contents === null) closeFilePreview(preview.id);
}

type ReloadedFile = Pick<
  FilePreview,
  "filename" | "mimeType" | "sizeBytes" | "sourceVersion"
> & { sourceUuid: string; contents: FileContents };

/** Put a fresher copy into the preview of that source, keeping its `id` so
 * the reader keeps their place; a reload for any other preview is dropped. */
export function reloadFilePreview(file: ReloadedFile): void {
  arriving.delete(file.sourceUuid);
  if (current?.sourceUuid !== file.sourceUuid) {
    release(file.contents);
    return;
  }
  watchedVersion = file.sourceVersion;
  // It answers a preview still waiting for its file, as a press's would.
  fill(
    current.transferId === null ? { ...file, transferId: current.id } : file,
  );
}

export function beginFilePreviewScroll(id: string): void {
  if (current?.id === id) scrollingPreviewId = id;
}

export function finishFilePreviewScroll(id: string): void {
  if (scrollingPreviewId !== id) return;
  scrollingPreviewId = null;
  if (deferredReplacement === null) return;
  release(current!.contents);
  current = deferredReplacement;
  deferredReplacement = null;
  announce();
}

export function warmFilePreview(
  sourceUuid: string,
  filename: string,
  sourceVersion: string | null,
  blob: Blob,
  cacheKey?: string | null,
): void {
  remember(sourceUuid, { warm: { filename, sourceVersion, blob, cacheKey } });
}

/** Take the warmed copy of exactly this source revision, if there is one. */
export function warmedContents(
  sourceUuid: string | null,
  filename: string,
  version: string | null,
): FileContents | null {
  const memory = sourceUuid === null ? undefined : sources.get(sourceUuid);
  const warm = memory?.warm;
  if (warm?.filename !== filename || warm.sourceVersion !== version)
    return null;
  memory!.warm = undefined;
  return { blob: warm.blob, url: URL.createObjectURL(warm.blob) };
}

/** Ask once for an enabled preview button's file when it scrolls into view. */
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
  if (current !== null) display(null);
  sources.clear();
  arriving.clear();
  stranded = null;
}

/** Keep the open preview through a reconnect: a file in hand stays, and a
 * button's preview still waiting for one asks the next connection once that
 * has replayed (`resumeFilePreview`). Transfers in flight end with the
 * connection. */
export function retainFilePreview(): void {
  arriving.clear();
  if (current?.sourceUuid != null && current.transferId === null)
    stranded = current.id;
}

/** Open the button preview a page reload closed, waiting for the file its
 * button is asked for once the connection has replayed. */
export function restoreFilePreview(): void {
  const kept = openHere.get();
  if (current !== null || kept === null) return;
  const id = randomUuid();
  display({
    id,
    transferId: null,
    filename: kept.filename,
    mimeType: kept.mimeType,
    sizeBytes: 0,
    contents: null,
    sourceUuid: kept.sourceUuid,
    sourceVersion: null,
  });
  stranded = id;
}

/** Once a connection has replayed, the button whose stranded preview should
 * ask for its file again, as the preview's Reload does (a press would run the
 * button's callbacks); null for none. A preview whose button no longer takes
 * presses keeps any file it has, and otherwise closes. */
export function resumeFilePreview(
  accepts: (sourceUuid: string) => boolean,
): string | null {
  const preview = current;
  const waiting = preview !== null && preview.id === stranded;
  stranded = null;
  if (!waiting || preview.sourceUuid === null) return null;
  if (accepts(preview.sourceUuid)) return preview.sourceUuid;
  if (preview.contents === null) closeFilePreview(preview.id);
  return null;
}

/** Where the reader of this source's preview last stopped scrolling, kept
 * for a page reload; 0 for the top. */
export function previewPlace(sourceUuid: string | null): number {
  const kept = openHere.get();
  return kept !== null && kept.sourceUuid === sourceUuid ? kept.place : 0;
}

export function rememberPreviewPlace(id: string, place: number): void {
  const kept = openHere.get();
  if (current?.id === id && kept?.sourceUuid === current.sourceUuid)
    openHere.set({ ...kept, place });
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
  /** Runs ahead of the revision shown while a reload waits for a scroll. */
  watchedVersion: (): string | null => watchedVersion,
};
