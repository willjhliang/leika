import {
  afterEach,
  beforeEach,
  describe,
  expect,
  it,
  vi,
  type MockInstance,
} from "vitest";

import {
  abortFilePreviewTransfer,
  acceptFilePreview,
  beginFilePreviewScroll,
  cancelPendingFilePreview,
  closeFilePreview,
  filePreviewStore,
  finishFilePreviewScroll,
  noteReloadStarted,
  observePreviewWarming,
  openFilePreview,
  previewKindFor,
  previewMemoryKey,
  receiveFilePreviewImage,
  receiveFilePreviewPart,
  receiveFilePreviewReady,
  receiveFilePreviewText,
  reloadFilePreview,
  reloadIsOnItsWay,
  requestFilePreview,
  resetFilePreviewState,
  resolveFilePreview,
  warmedContents,
  warmFilePreview,
  type FileContents,
} from "./filePreview";
import type { GuiPreviewTextMessage } from "./WebsocketMessages";

const metadata = (id: string, sourceUuid: string | null = "button") => ({
  id,
  filename: "notes.md",
  mimeType: "text/markdown",
  sizeBytes: 4,
  contents: null,
  sourceUuid,
  sourceVersion: "1:4",
});
const contents = (): FileContents => ({
  url: `blob:${crypto.randomUUID()}`,
  blob: new Blob(["# hi"]),
});
const reload = (
  next: FileContents,
  sourceVersion = "2:9",
  filename = "notes.md",
) =>
  reloadFilePreview({
    sourceUuid: "button",
    filename,
    mimeType: "text/markdown",
    sizeBytes: next.blob.size,
    contents: next,
    sourceVersion,
  });
/** One part of a source's text stream. */
const text = (uuid: string, part: Partial<GuiPreviewTextMessage> = {}): void =>
  receiveFilePreviewText({
    type: "GuiPreviewTextMessage",
    uuid,
    filename: "report.md",
    mime_type: "text/markdown",
    size_bytes: 100_000,
    text: "# First screen",
    stream_uuid: "stream",
    source_version: "version",
    part_index: 0,
    done: false,
    ...part,
  });
const shown = () => filePreviewStore.snapshot();

let revoke: MockInstance<typeof URL.revokeObjectURL>;
beforeEach(() => {
  revoke = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);
});
afterEach(() => {
  resetFilePreviewState();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("previewKindFor", () => {
  it.each([
    // Media gets players.
    ["image/png", "field.png", "image"],
    ["IMAGE/PNG", "FIELD.PNG", "image"],
    ["video/mp4", "clip.mp4", "video"],
    ["audio/mpeg", "take.mp3", "audio"],
    ["application/pdf", "paper.pdf", "pdf"],
    // `text/plain` is writing; typed text is records.
    ["text/plain", "notes.txt", "prose"],
    ["text/plain; charset=utf-8", "notes.txt", "prose"],
    ["application/octet-stream", "notes.txt", "prose"],
    ["text/csv", "readings.csv", "text"],
    ["application/json", "tsconfig.json", "text"],
    ["application/ld+json", "meta.jsonld", "text"],
    ["application/octet-stream", "app.log", "text"],
    ["application/octet-stream", "pyproject.toml", "text"],
    // The extension decides markdown whatever the MIME table says.
    ["text/markdown", "README.md", "markdown"],
    ["text/plain", "README.md", "markdown"],
    ["application/octet-stream", "notes.markdown", "markdown"],
    // SVG can carry script, so it is shown as source.
    ["image/svg+xml", "logo.svg", "text"],
    ["application/zip", "bundle.zip", "unsupported"],
    ["application/octet-stream", "weights.bin", "unsupported"],
    // A leading dot names the file; it is not an extension.
    ["application/octet-stream", ".gitignore", "unsupported"],
  ])("%s %s is %s", (mimeType, filename, kind) => {
    expect(previewKindFor(mimeType, filename)).toBe(kind);
  });
});

describe("the preview store", () => {
  it("keys remembered display state by source identity", () => {
    expect(previewMemoryKey(metadata("a", "first"))).toBe("file-source:first");
    expect(previewMemoryKey(metadata("b", null))).toBe("file-name:notes.md");
  });

  it("clears previews, reload markers, and warmed files on disconnect", () => {
    const arrived = contents();
    openFilePreview({ ...metadata("a"), contents: arrived });
    noteReloadStarted("button");
    warmFilePreview("button", "warm.md", "1", new Blob(["ready"]));

    resetFilePreviewState();

    expect(shown()).toBeNull();
    expect(reloadIsOnItsWay("button")).toBe(false);
    expect(warmedContents("button", "warm.md", "1")).toBeNull();
    expect(revoke).toHaveBeenCalledWith(arrived.url);
  });

  it("unwinds failed preview and reload transfers without losing good contents", () => {
    requestFilePreview("button", "Read notes");
    acceptFilePreview(metadata("failed"));
    abortFilePreviewTransfer("failed", null);
    expect(shown()).toBeNull();

    openFilePreview(metadata("loaded"));
    const arrived = contents();
    resolveFilePreview("loaded", arrived);
    noteReloadStarted("button");
    abortFilePreviewTransfer("reload-transfer", "button");
    expect(shown()?.contents).toBe(arrived);
    expect(reloadIsOnItsWay("button")).toBe(false);
  });

  it("opens on the click and keeps its identity when metadata and bytes arrive", () => {
    requestFilePreview("button", "Read notes");
    const pending = shown()!;
    expect(pending).toMatchObject({
      filename: "Read notes",
      contents: null,
      transferId: null,
      sourceVersion: null,
    });
    expect(acceptFilePreview(metadata("transfer"))).toBe(true);
    const arrived = contents();
    resolveFilePreview("transfer", arrived);
    expect(shown()).toMatchObject({
      id: pending.id,
      transferId: "transfer",
      filename: "notes.md",
      contents: arrived,
    });
  });

  it("uses warm metadata without displaying unverified warm bytes", () => {
    const blob = new Blob(["# cached"], { type: "text/markdown" });
    warmFilePreview("button", "notes.md", "old-version", blob);
    requestFilePreview("button", "Read notes");
    expect(shown()).toMatchObject({
      filename: "notes.md",
      mimeType: "text/markdown",
      sizeBytes: blob.size,
      contents: null,
      sourceVersion: null,
    });
    expect(warmedContents("button", "notes.md", "old-version")?.blob).toBe(
      blob,
    );
  });

  it("never reopens a dialog dismissed before its metadata or bytes arrived", () => {
    requestFilePreview("button", "Read notes");
    closeFilePreview(shown()!.id);
    const warm = contents();
    expect(acceptFilePreview({ ...metadata("transfer"), contents: warm })).toBe(
      false,
    );
    expect(revoke).toHaveBeenCalledWith(warm.url);

    openFilePreview(metadata("a"));
    closeFilePreview("a");
    const late = contents();
    resolveFilePreview("a", late);
    expect(shown()).toBeNull();
    expect(revoke).toHaveBeenCalledWith(late.url);
  });

  it("cancels only an unfulfilled request for the failed source", () => {
    requestFilePreview("button", "Read notes");
    const pending = shown();
    cancelPendingFilePreview("other");
    expect(shown()).toBe(pending);
    cancelPendingFilePreview("button");
    expect(shown()).toBeNull();

    requestFilePreview("button", "Read notes");
    acceptFilePreview(metadata("started"));
    const started = shown();
    cancelPendingFilePreview("button");
    expect(shown()).toBe(started);
  });

  it("drops superseded replies while keeping script previews available", () => {
    requestFilePreview("first", "First");
    requestFilePreview("second", "Second");
    const pending = shown();
    expect(acceptFilePreview(metadata("late", "first"))).toBe(false);
    expect(shown()).toBe(pending);
    expect(acceptFilePreview(metadata("current", "second"))).toBe(true);
    expect(acceptFilePreview(metadata("duplicate", "second"))).toBe(false);
    expect(shown()?.id).toBe(pending?.id);
    expect(acceptFilePreview(metadata("script", null))).toBe(true);
    expect(shown()?.id).toBe("script");
  });

  it("shows warmed contents at the press, then owns the fresh copy", () => {
    warmFilePreview("button", "notes.md", "1:4", new Blob(["# early"]));
    const early = warmedContents("button", "notes.md", "1:4");
    openFilePreview({ ...metadata("a"), contents: early });
    // Opening consumes the warmed copy.
    expect(warmedContents("button", "notes.md", "1:4")).toBeNull();

    const fresh = contents();
    resolveFilePreview("a", fresh);
    expect(revoke).toHaveBeenCalledWith(early!.url);
    expect(shown()?.contents).toBe(fresh);
  });

  it("never shares warmed bytes across sources or revisions", () => {
    warmFilePreview("first", "notes.md", "1", new Blob(["first"]));
    warmFilePreview("second", "notes.md", "1", new Blob(["second"]));

    expect(warmedContents("first", "notes.md", "1")?.blob.size).toBe(5);
    expect(warmedContents("second", "notes.md", "1")?.blob.size).toBe(6);
    expect(warmedContents("first", "notes.md", "2")).toBeNull();
    expect(warmedContents("first", "renamed.md", "1")).toBeNull();
  });

  it("swaps a fresher copy and its metadata without reopening", () => {
    // Same id, so the reader keeps their place; the new version is what the
    // next watch asks against.
    openFilePreview(metadata("a"));
    const first = contents();
    resolveFilePreview("a", first);
    const second = contents();
    reload(second, "2:9", "report.md");
    expect(revoke).toHaveBeenCalledWith(first.url);
    expect(shown()).toMatchObject({
      id: "a",
      filename: "report.md",
      contents: second,
      sourceVersion: "2:9",
    });
    expect(filePreviewStore.watchedVersion()).toBe("2:9");

    openFilePreview(metadata("b"));
    expect(revoke).toHaveBeenCalledWith(second.url);
    expect(shown()?.id).toBe("b");
  });

  it("holds the newest copy while the reader scrolls, and drops it on close", () => {
    requestFilePreview("button", "Read notes");
    const id = shown()!.id;
    const first = contents();
    acceptFilePreview({ ...metadata("transfer"), contents: first });
    beginFilePreviewScroll(id);

    const fresh = contents();
    resolveFilePreview("transfer", fresh);
    const second = contents();
    reload(second, "2");
    // The watched version advances anyway, so a long scroll never downloads
    // the same version once per polling tick.
    expect(shown()?.contents).toBe(first);
    expect(revoke).toHaveBeenCalledWith(fresh.url);
    expect(revoke).not.toHaveBeenCalledWith(first.url);
    expect(filePreviewStore.watchedVersion()).toBe("2");

    finishFilePreviewScroll(id);
    expect(shown()?.contents).toBe(second);
    expect(revoke).toHaveBeenCalledWith(first.url);

    beginFilePreviewScroll(id);
    const held = contents();
    reload(held, "3");
    closeFilePreview(id);
    expect(revoke).toHaveBeenCalledWith(second.url);
    expect(revoke).toHaveBeenCalledWith(held.url);
    expect(filePreviewStore.watchedVersion()).toBeNull();
    finishFilePreviewScroll(id);
    expect(shown()).toBeNull();
  });

  it("forgets a copy that never arrived when the reader moves on", () => {
    // Otherwise the source stays busy for the session and is never watched.
    openFilePreview(metadata("a"));
    noteReloadStarted("button");
    closeFilePreview("a");
    expect(reloadIsOnItsWay("button")).toBe(false);

    openFilePreview(metadata("b"));
    noteReloadStarted("button");
    openFilePreview(metadata("c"));
    expect(reloadIsOnItsWay("button")).toBe(false);
  });

  it("lets go of a reload for a preview nobody or something else is showing", () => {
    const unread = contents();
    reload(unread);
    expect(revoke).toHaveBeenCalledWith(unread.url);
    expect(shown()).toBeNull();

    openFilePreview(metadata("a", "other-button"));
    const showing = contents();
    resolveFilePreview("a", showing);
    const late = contents();
    reload(late);
    expect(revoke).toHaveBeenCalledWith(late.url);
    expect(shown()?.contents).toBe(showing);
  });
});

describe("streamed text", () => {
  it("opens a cached first screen locally and keeps it through metadata", () => {
    text("source");
    expect(shown()).toBeNull();
    requestFilePreview("source", "Read report");
    const pending = shown()!;
    expect(pending.textLead).toBe("# First screen");
    acceptFilePreview({
      ...pending,
      id: "transfer",
      transferId: undefined,
      textLead: undefined,
    });
    expect(shown()).toMatchObject({
      id: pending.id,
      transferId: "transfer",
      textLead: "# First screen",
    });
  });

  it("does not let late parts reopen dismissed or replace unrelated previews", () => {
    requestFilePreview("source", "Read report");
    closeFilePreview(shown()!.id);
    text("source", { stream_uuid: "late" });
    expect(shown()).toBeNull();
    requestFilePreview("other", "Other report");
    text("source", { stream_uuid: "later" });
    expect(shown()!.filename).toBe("Other report");
  });

  it("bounds and clears the first-screen cache", () => {
    for (let index = 0; index < 9; index++) text(String(index));
    requestFilePreview("0", "Evicted");
    expect(shown()!.textLead).toBeUndefined();
    requestFilePreview("8", "Retained");
    expect(shown()!.textLead).toBe("# First screen");
    resetFilePreviewState();
    requestFilePreview("8", "Cleared");
    expect(shown()!.textLead).toBeUndefined();
  });

  it("decodes a first screen from the matching transfer of a script-sent file", () => {
    openFilePreview({ ...metadata("transfer", null), sizeBytes: 100_000 });
    receiveFilePreviewPart("other", new TextEncoder().encode("Wrong"));
    expect(shown()!.textLead).toBeUndefined();
    receiveFilePreviewPart(
      "transfer",
      new TextEncoder().encode("a".repeat(8191) + "😀"),
    );
    expect(shown()!.textLead).toBe("a".repeat(8191));
    receiveFilePreviewPart("transfer", new TextEncoder().encode("Replacement"));
    expect(shown()!.textLead).toHaveLength(8191);
  });

  it("extends one stream through metadata and ignores duplicates or out-of-order parts", () => {
    requestFilePreview("source", "Read stream");
    text("source");
    const pending = shown()!;
    text("source", { text: "wrong", part_index: 2 });
    text("source");
    expect(shown()!.textStream!.text).toBe("# First screen");
    acceptFilePreview({
      ...pending,
      textStream: undefined,
      id: "transfer",
      sourceVersion: "version",
    });
    text("source", { text: " more", part_index: 1, done: true });
    expect(shown()!.textStream).toMatchObject({
      text: "# First screen more",
      complete: true,
    });
    expect(shown()!.id).toBe(pending.id);
  });

  it("caches completed text without reopening a dismissed preview or restarting unchanged text", () => {
    text("source");
    text("source", { text: " more", part_index: 1, done: true });
    expect(shown()).toBeNull();
    requestFilePreview("source", "Read stream");
    const stream = shown()!.textStream;
    text("source");
    expect(shown()!.textStream).toBe(stream);
    closeFilePreview(shown()!.id);
    text("source", { stream_uuid: "new-version" });
    expect(shown()).toBeNull();
  });

  it("retains ready images with the warmed stream and ignores stale streams", () => {
    const url = `/leika-assets/${"a".repeat(64)}-8x6.png?w=8&h=6`;
    const part = (stream: string) =>
      text("report", {
        text: "![Figure](<plot é.png>)",
        stream_uuid: stream,
        done: true,
      });
    const image = (stream: string, source = "plot é.png") =>
      receiveFilePreviewImage({
        type: "GuiPreviewImageMessage",
        uuid: "report",
        stream_uuid: stream,
        source,
        url,
      });
    const sources = () => shown()?.textStream?.imageSources;

    part("old");
    image("old");
    requestFilePreview("report", "Report");
    expect(sources()?.get("http://leika.invalid/plot%20%C3%A9.png")).toBe(url);
    part("new");
    image("old");
    expect(sources()).toBeUndefined();
    image("new");
    expect(sources()?.size).toBe(1);
    closeFilePreview(shown()!.id);
    image("new", "second.png");
    expect(shown()).toBeNull();
    resetFilePreviewState();
    image("new");
    requestFilePreview("report", "Report");
    expect(shown()?.textStream).toBeUndefined();
  });
});

describe("reopening retained Markdown", () => {
  const ready = (
    requestUuid: string | null,
    key = "original",
    reused = false,
  ) =>
    receiveFilePreviewReady({
      type: "GuiPreviewReadyMessage",
      uuid: "source",
      request_uuid: requestUuid,
      cache_key: key,
      source_version: "version",
      reused,
    });
  const complete = () => {
    const request = requestFilePreview("source", "Report");
    ready(request.requestUuid);
    acceptFilePreview({
      ...metadata("transfer", "source"),
      sourceVersion: "version",
    });
    const blob = new Blob(["# Report"], { type: "text/markdown" });
    resolveFilePreview("transfer", { blob, url: "blob:report" });
    closeFilePreview(request.requestUuid);
    return { request, blob };
  };

  it("keeps a confirmed copy for the next press", () => {
    const { blob } = complete();
    const reopened = requestFilePreview("source", "Report");
    expect(reopened.cachedKey).toBe("original");
    expect(shown()!.contents!.blob).toBe(blob);
    expect(filePreviewStore.watchedVersion()).toBeNull();
    ready(reopened.requestUuid, "original", true);
    expect(filePreviewStore.watchedVersion()).toBe("version");
  });

  it("ignores late confirmations and never tags old bytes with an arriving revision", () => {
    const { request, blob } = complete();
    const reopened = requestFilePreview("source", "Report");
    ready(request.requestUuid, "original", true);
    expect(shown()!.transferId).toBeNull();
    ready(reopened.requestUuid, "changed");
    expect(shown()!.cacheKey).toBe("original");
    closeFilePreview(reopened.requestUuid);
    const again = requestFilePreview("source", "Report");
    expect(again.cachedKey).toBe("original");
    expect(shown()!.contents!.blob).toBe(blob);
  });

  it("falls back to an ordinary open once newer files push it out", () => {
    complete();
    for (let index = 0; index < 8; index += 1) {
      warmFilePreview(String(index), "other.md", "1", new Blob(["other"]));
    }
    expect(requestFilePreview("source", "Report").cachedKey).toBeNull();
    expect(shown()!.contents).toBeNull();
  });
});

describe("preview button warming", () => {
  it("asks once when an enabled button comes into view", () => {
    const observers: {
      callback: IntersectionObserverCallback;
      disconnect: () => void;
    }[] = [];
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        disconnect = vi.fn();
        observe = vi.fn();
        constructor(public callback: IntersectionObserverCallback) {
          observers.push(this);
        }
      },
    );
    const send = vi.fn();
    const node = {} as Element;

    observePreviewWarming(false, node, "button", send)();
    expect(observers).toHaveLength(0);

    const stop = observePreviewWarming(true, node, "button", send);
    const [observer] = observers;
    const entries = (isIntersecting: boolean) =>
      [{ isIntersecting }] as IntersectionObserverEntry[];
    observer.callback(entries(false), observer as never);
    expect(send).not.toHaveBeenCalled();
    observer.callback(entries(true), observer as never);
    expect(send).toHaveBeenCalledExactlyOnceWith({
      type: "GuiPreviewWarmMessage",
      uuid: "button",
    });
    expect(observer.disconnect).toHaveBeenCalled();
    stop();
  });
});
