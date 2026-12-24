import { afterEach, describe, expect, it, vi } from "vitest";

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
  previewPageSource,
  receiveFilePreviewImage,
  receiveFilePreviewPart,
  receiveFilePreviewReady,
  receiveFilePreviewText,
  reloadFilePreview,
  reloadIsOnItsWay,
  requestFilePreview,
  resetFilePreviewState,
  resolveFilePreview,
  resumeFilePreview,
  retainFilePreview,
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
const accept = (id: string, sourceUuid: string | null = "button") =>
  acceptFilePreview(metadata(id, sourceUuid));
const reload = (next: FileContents, version = "2:9", filename = "notes.md") =>
  reloadFilePreview({
    sourceUuid: "button",
    filename,
    mimeType: "text/markdown",
    sizeBytes: next.blob.size,
    contents: next,
    sourceVersion: version,
  });
/** One part of the button's text stream. */
const text = (part: Partial<GuiPreviewTextMessage> = {}) =>
  receiveFilePreviewText({
    type: "GuiPreviewTextMessage",
    uuid: "button",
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
const FIGURE = `/leika-assets/${"a".repeat(64)}.png?w=8&h=6`;
const image = (stream: string, source = "plot é.png") =>
  receiveFilePreviewImage({
    type: "GuiPreviewImageMessage",
    uuid: "button",
    stream_uuid: stream,
    source,
    url: FIGURE,
  });
const ready = (requestUuid: string | null, key: string, reused = false) =>
  receiveFilePreviewReady({
    type: "GuiPreviewReadyMessage",
    uuid: "button",
    request_uuid: requestUuid,
    cache_key: key,
    source_version: "version",
    reused,
  });
const abort = (transferId: string, sourceUuid: string | null = null) =>
  abortFilePreviewTransfer(transferId, sourceUuid);
const firstPart = (transferId: string, value: string) =>
  receiveFilePreviewPart(transferId, new TextEncoder().encode(value));
const shown = () => filePreviewStore.snapshot();
const press = (source = "button") =>
  requestFilePreview(source, "Read notes").requestUuid;

// What a late or misdirected message can find on screen.
const started = () => {
  press();
  accept("started");
};
const loaded = () => {
  openFilePreview(metadata("loaded"));
  resolveFilePreview("loaded", contents());
};
const scripted = () =>
  openFilePreview({ ...metadata("transfer", null), sizeBytes: 100_000 });
const dismissedPress = () => {
  text();
  press();
  closeFilePreview(shown()!.id);
};

const revoke = vi
  .spyOn(URL, "revokeObjectURL")
  .mockImplementation(() => undefined);
afterEach(() => {
  resetFilePreviewState();
  revoke.mockClear();
  vi.unstubAllGlobals();
});

describe("previewKindFor", () => {
  it.each([
    // Documents: writing, pages and PDFs.
    ["text/markdown", "README.md", "markdown"],
    ["text/plain", "notes.txt", "prose"],
    ["text/plain; charset=utf-8", "notes.txt", "prose"],
    ["text/html", "report.html", "html"],
    ["TEXT/HTML", "REPORT.HTM", "html"],
    ["application/pdf", "paper.pdf", "pdf"],
    // The extension decides whatever the MIME table says.
    ["text/plain", "README.md", "markdown"],
    ["application/octet-stream", "notes.markdown", "markdown"],
    ["application/octet-stream", "notes.txt", "prose"],
    ["application/octet-stream", "report.htm", "html"],
    ["application/octet-stream", "paper.pdf", "pdf"],
    // Any other file, media and data included, is offered as a download.
    ["image/png", "field.png", "unsupported"],
    ["image/svg+xml", "logo.svg", "unsupported"],
    ["video/mp4", "clip.mp4", "unsupported"],
    ["audio/mpeg", "take.mp3", "unsupported"],
    ["text/csv", "readings.csv", "unsupported"],
    ["application/json", "tsconfig.json", "unsupported"],
    ["application/yaml", "config.yaml", "unsupported"],
    ["application/octet-stream", "app.log", "unsupported"],
    ["application/xhtml+xml", "page.xhtml", "unsupported"],
    ["application/zip", "bundle.zip", "unsupported"],
    // A leading dot names the file; it is not an extension.
    ["application/octet-stream", ".txt", "unsupported"],
  ])("%s %s is %s", (mimeType, filename, kind) => {
    expect(previewKindFor(mimeType, filename)).toBe(kind);
  });
});

describe("previewPageSource", () => {
  const PRELUDE = '<base href="about:srcdoc"><script>';
  it.each([
    // After the doctype, which must come first to keep standards mode.
    ["<!DOCTYPE html><p>Hi", "<!DOCTYPE html>"],
    [
      "\n<!-- built -->\n<!doctype html>\n<p>Hi",
      "\n<!-- built -->\n<!doctype html>",
    ],
    ["<p>No doctype", ""],
    // A doctype later than the start is not the document's.
    ["<p>Hi</p><!DOCTYPE html>", ""],
  ])("puts the prelude after the doctype of %j", (source, head) => {
    const page = previewPageSource(source);
    expect(page.startsWith(head + PRELUDE)).toBe(true);
    expect(page.endsWith(source.slice(head.length))).toBe(true);
  });

  it("finds no doctype past many comments without backtracking long", () => {
    const source = "<!-- a -->".repeat(10_000) + "<p>Hi";
    const started = performance.now();
    expect(previewPageSource(source).startsWith(PRELUDE)).toBe(true);
    expect(performance.now() - started).toBeLessThan(1000);
  });
});

describe("the preview store", () => {
  it("keys remembered display state by source identity", () => {
    expect(previewMemoryKey(metadata("a", "first"))).toBe("file-source:first");
    expect(previewMemoryKey(metadata("b", null))).toBe("file-name:notes.md");
  });

  it("opens on the press and keeps its identity as metadata and bytes arrive", () => {
    const id = press();
    expect(shown()).toMatchObject({
      id,
      filename: "Read notes",
      contents: null,
      transferId: null,
      sourceVersion: null,
    });
    expect(accept("transfer")).toBe(true);
    const arrived = contents();
    resolveFilePreview("transfer", arrived);
    expect(shown()).toMatchObject({
      id,
      transferId: "transfer",
      filename: "notes.md",
      contents: arrived,
    });
    // A file a script sends has no press and simply opens.
    expect(accept("script", null)).toBe(true);
    expect(shown()?.id).toBe("script");
  });

  it("names a press from the file its button announced, else its label", () => {
    const announced = { filename: "paper.pdf", mimeType: "application/pdf" };
    requestFilePreview("button", "Show paper", announced);
    expect(shown()).toMatchObject({ ...announced, contents: null });
    closeFilePreview(shown()!.id);
    const unknown = { filename: null, mimeType: null };
    requestFilePreview("button", "Show paper", unknown);
    expect(shown()).toMatchObject({
      filename: "Show paper",
      mimeType: "text/plain",
    });
  });

  it("names a press from a warmed file without showing unconfirmed bytes", () => {
    const blob = new Blob(["# cached"], { type: "text/markdown" });
    warmFilePreview("button", "notes.md", "old-version", blob);
    press();
    expect(shown()).toMatchObject({
      filename: "notes.md",
      mimeType: "text/markdown",
      sizeBytes: blob.size,
      contents: null,
      sourceVersion: null,
    });
    const warm = warmedContents("button", "notes.md", "old-version");
    expect(warm?.blob).toBe(blob);
  });

  it.each<[string, () => void]>([
    ["its source fails", () => cancelPendingFilePreview("button")],
    [
      "its transfer aborts",
      () => {
        accept("failed");
        abort("failed");
      },
    ],
  ])("closes a press with nothing to show when %s", (_, fail) => {
    press();
    fail();
    expect(shown()).toBeNull();
  });

  it.each<[string, () => void, () => unknown]>([
    ["late text", dismissedPress, () => text({ stream_uuid: "late" })],
    ["a late figure", dismissedPress, () => image("stream", "second.png")],
    ["another source's text", press, () => text({ uuid: "other" })],
    ["another stream's text", started, () => text({ stream_uuid: "other" })],
    ["another source's reply", press, () => accept("late", "first")],
    ["a second reply", started, () => accept("duplicate")],
    ["a reply after metadata", started, () => ready(shown()!.id, "new")],
    ["a failure elsewhere", press, () => cancelPendingFilePreview("other")],
    ["a failure once begun", started, () => cancelPendingFilePreview("button")],
    ["a reload abort", loaded, () => abort("reload", "button")],
    ["a late abort", loaded, () => abort("loaded")],
    ["another transfer's part", scripted, () => firstPart("other", "Wrong")],
  ])("ignores %s", (_, setup, deliver) => {
    setup();
    const before = shown();
    expect(deliver()).toBeFalsy();
    expect(shown()).toBe(before);
  });

  it.each<[string, () => void, (late: FileContents) => unknown]>([
    [
      "metadata for a dismissed press",
      dismissedPress,
      (late) => acceptFilePreview({ ...metadata("transfer"), contents: late }),
    ],
    [
      "bytes for a dismissed preview",
      () => {
        openFilePreview(metadata("a"));
        closeFilePreview("a");
      },
      (late) => resolveFilePreview("a", late),
    ],
    ["a reload with nothing open", () => {}, reload],
    [
      "a reload for another source",
      () => openFilePreview(metadata("a", "other")),
      reload,
    ],
  ])("drops %s and revokes its URL", (_, setup, deliver) => {
    setup();
    const before = shown();
    const late = contents();
    expect(deliver(late)).toBeFalsy();
    expect(shown()).toBe(before);
    expect(revoke).toHaveBeenCalledWith(late.url);
  });

  it.each<[string, () => void]>([
    ["the preview closes", () => closeFilePreview("a")],
    ["another preview opens", () => openFilePreview(metadata("b"))],
    ["its transfer aborts", () => abort("reload", "button")],
    ["it lands", () => reload(contents())],
    ["the connection resets", resetFilePreviewState],
  ])("forgets a reload on its way when %s", (_, act) => {
    // Otherwise the source stays busy for the session and is never watched.
    openFilePreview(metadata("a"));
    noteReloadStarted("button");
    expect(reloadIsOnItsWay("button")).toBe(true);
    act();
    expect(reloadIsOnItsWay("button")).toBe(false);
  });

  it("clears previews, text and warmed files on disconnect", () => {
    const arrived = contents();
    text();
    warmFilePreview("button", "warm.md", "1", new Blob(["ready"]));
    openFilePreview({ ...metadata("a"), contents: arrived });
    resetFilePreviewState();
    expect(shown()).toBeNull();
    expect(revoke).toHaveBeenCalledWith(arrived.url);
    expect(warmedContents("button", "warm.md", "1")).toBeNull();
    image("stream");
    press();
    expect(shown()).toMatchObject({
      textLead: undefined,
      textStream: undefined,
    });
  });
});

describe("reconnects", () => {
  it("keep a preview with its file, which asks for nothing", () => {
    const arrived = contents();
    openFilePreview({ ...metadata("a"), contents: arrived });
    retainFilePreview();
    expect(shown()).toMatchObject({ id: "a", contents: arrived });
    expect(resumeFilePreview(() => true)).toBeNull();
    expect(revoke).not.toHaveBeenCalled();
  });

  it("let a press they cut off ask the next connection once, as Reload does", () => {
    const id = press();
    retainFilePreview();
    expect(resumeFilePreview(() => true)).toBe("button");
    expect(resumeFilePreview(() => true)).toBeNull();
    const arrived = contents();
    reload(arrived);
    // Answered, it is no longer a press waiting for its file.
    expect(shown()).toMatchObject({ id, transferId: id, contents: arrived });
    cancelPendingFilePreview("button");
    expect(shown()?.id).toBe(id);
  });

  it("close a press they cut off whose button takes no presses", () => {
    press();
    retainFilePreview();
    expect(resumeFilePreview(() => false)).toBeNull();
    expect(shown()).toBeNull();
  });

  it("leave a press made on the new connection to its own answer", () => {
    retainFilePreview();
    press();
    expect(resumeFilePreview(() => true)).toBeNull();
  });

  it("close a press they cut off whose reload aborts", () => {
    press();
    retainFilePreview();
    resumeFilePreview(() => true);
    abort("reload", "button");
    expect(shown()).toBeNull();
  });
});

describe("a page reload", () => {
  const storage = new Map<string, string>();
  /** The module as a page load starts it, over this tab's storage. */
  const load = async () => {
    vi.stubGlobal("window", {
      sessionStorage: {
        getItem: (key: string) => storage.get(key) ?? null,
        setItem: (key: string, value: string) => storage.set(key, value),
      },
    });
    vi.resetModules();
    return import("./filePreview");
  };

  it("reopens the button preview the tab showed, at its reader's place", async () => {
    storage.clear();
    const before = await load();
    before.openFilePreview({ ...metadata("a"), contents: contents() });
    before.rememberPreviewPlace("a", 600);

    const after = await load();
    after.restoreFilePreview();
    expect(after.filePreviewStore.snapshot()).toMatchObject({
      filename: "notes.md",
      mimeType: "text/markdown",
      contents: null,
      transferId: null,
      sourceUuid: "button",
    });
    expect(after.previewPlace("button")).toBe(600);
    expect(after.resumeFilePreview(() => true)).toBe("button");
    after.closeFilePreview(after.filePreviewStore.snapshot()!.id);

    const closed = await load();
    closed.restoreFilePreview();
    expect(closed.filePreviewStore.snapshot()).toBeNull();
  });

  it("reopens no file a script sent, which no button can send again", async () => {
    storage.clear();
    const before = await load();
    before.openFilePreview({ ...metadata("a", null), contents: contents() });
    const after = await load();
    after.restoreFilePreview();
    expect(after.filePreviewStore.snapshot()).toBeNull();
  });
});

describe("warmed files", () => {
  it("shows a warmed copy once, then owns the fresh copy", () => {
    warmFilePreview("button", "notes.md", "1:4", new Blob(["# early"]));
    const early = warmedContents("button", "notes.md", "1:4");
    openFilePreview({ ...metadata("a"), contents: early });
    expect(warmedContents("button", "notes.md", "1:4")).toBeNull();
    const fresh = contents();
    resolveFilePreview("a", fresh);
    expect(revoke).toHaveBeenCalledWith(early!.url);
    expect(shown()?.contents).toBe(fresh);
  });

  // Warmed bytes are never shared across sources or revisions.
  it.each([
    ["first", "notes.md", "1", 5],
    ["second", "notes.md", "1", 6],
    ["first", "notes.md", "2", undefined],
    ["first", "renamed.md", "1", undefined],
  ])("%s's %s at %s has size %s", (source, name, version, size) => {
    warmFilePreview("first", "notes.md", "1", new Blob(["first"]));
    warmFilePreview("second", "notes.md", "1", new Blob(["second"]));
    expect(warmedContents(source, name, version)?.blob.size).toBe(size);
  });
});

describe("reloads", () => {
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
    const id = press();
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
});

describe("streamed text", () => {
  it("opens a press on its cached first screen and extends it through metadata", () => {
    text();
    expect(shown()).toBeNull();
    const id = press();
    const pending = shown()!;
    expect(pending.textLead).toBe("# First screen");
    acceptFilePreview({
      ...pending,
      id: "transfer",
      transferId: undefined,
      textLead: undefined,
      textStream: undefined,
    });
    text({ text: " more", part_index: 1, done: true });
    expect(shown()).toMatchObject({
      id,
      transferId: "transfer",
      textLead: "# First screen",
      textStream: { text: "# First screen more", complete: true },
    });
  });

  it("names a press still waiting for metadata from its stream's first part", () => {
    press();
    text();
    expect(shown()).toMatchObject({
      filename: "report.md",
      mimeType: "text/markdown",
      sizeBytes: 100_000,
      textLead: "# First screen",
    });
  });

  it.each([
    ["a part that skips ahead", false, { part_index: 2 }],
    ["a repeated first part", false, {}],
    // A click revalidating an unchanged warmed file must not restart its reader.
    ["a first part once complete", true, {}],
    ["a part after the last", true, { part_index: 1 }],
  ])("keeps a stream unchanged by %s", (_, done, part) => {
    text({ done });
    press();
    const stream = shown()!.textStream;
    text({ text: "wrong", ...part });
    expect(shown()!.textStream).toBe(stream);
  });

  it("keeps the first screens of the eight sources touched last", () => {
    for (let index = 0; index < 9; index++) text({ uuid: String(index) });
    // A file warmed later joins the source's first screen, not replaces it.
    warmFilePreview("8", "report.md", "version", new Blob(["# Report"]));
    press("0");
    expect(shown()!.textLead).toBeUndefined();
    press("8");
    expect(shown()!.textLead).toBe("# First screen");
  });

  it("drops the oldest streams past the text bound, but not their first screens", () => {
    const half = "x".repeat(1024 * 1024);
    text({ uuid: "old", text: half });
    text({ uuid: "new", text: half + "x" });
    press("old");
    expect(shown()).toMatchObject({ textLead: half, textStream: undefined });
    press("new");
    expect(shown()!.textStream!.text).toHaveLength(half.length + 1);
  });

  it("decodes a first screen from a script-sent file's first part", () => {
    scripted();
    firstPart("transfer", "a".repeat(8191) + "😀");
    expect(shown()!.textLead).toBe("a".repeat(8191));
    firstPart("transfer", "Replacement");
    expect(shown()!.textLead).toHaveLength(8191);
  });

  it.each([
    ["a page, drawn whole", "report.html", "text/html"],
    ["a file offered as a download", "readings.csv", "text/csv"],
  ])("takes no first screen from %s", (_, filename, mimeType) => {
    openFilePreview({ ...metadata("transfer", null), filename, mimeType });
    firstPart("transfer", "<p>First part");
    expect(shown()!.textLead).toBeUndefined();
  });

  it("keeps ready figures with their stream and ignores stale streams", () => {
    const part = (stream: string) =>
      text({
        text: "![Figure](<plot é.png>)",
        stream_uuid: stream,
        done: true,
      });
    const figures = () => shown()?.textStream?.imageSources;
    part("old");
    image("old");
    press();
    expect(figures()?.get("http://leika.invalid/plot%20%C3%A9.png")).toBe(
      FIGURE,
    );
    part("new");
    image("old");
    expect(figures()).toBeUndefined();
    image("new");
    expect(figures()?.size).toBe(1);
  });
});

describe("reopening retained Markdown", () => {
  /** Read a file to the end and close it; returns the press and its bytes. */
  const readAndClose = () => {
    const request = requestFilePreview("button", "Report");
    ready(request.requestUuid, "original");
    acceptFilePreview({ ...metadata("transfer"), sourceVersion: "version" });
    const blob = new Blob(["# Report"], { type: "text/markdown" });
    resolveFilePreview("transfer", { blob, url: "blob:report" });
    closeFilePreview(request.requestUuid);
    return { request, blob };
  };

  it("shows a confirmed copy at the next press, tagged only by its own revision", () => {
    const { request, blob } = readAndClose();
    const reopened = requestFilePreview("button", "Report");
    expect(reopened.cachedKey).toBe("original");
    expect(shown()!.contents!.blob).toBe(blob);
    expect(filePreviewStore.watchedVersion()).toBeNull();
    ready(request.requestUuid, "original", true);
    ready(reopened.requestUuid, "changed", true);
    expect(shown()!.transferId).toBeNull();
    ready(reopened.requestUuid, "changed");
    expect(shown()!.cacheKey).toBe("original");
    ready(reopened.requestUuid, "original", true);
    expect(filePreviewStore.watchedVersion()).toBe("version");

    closeFilePreview(reopened.requestUuid);
    const again = requestFilePreview("button", "Report");
    expect(again.cachedKey).toBe("original");
    expect(shown()!.contents!.blob).toBe(blob);
  });

  it("falls back to an ordinary open once newer files push it out", () => {
    readAndClose();
    for (let index = 0; index < 8; index += 1) {
      warmFilePreview(String(index), "other.md", "1", new Blob(["other"]));
    }
    expect(requestFilePreview("button", "Report").cachedKey).toBeNull();
    expect(shown()!.contents).toBeNull();
  });
});

describe("preview button warming", () => {
  it("asks once when an enabled button comes into view", () => {
    const callbacks: IntersectionObserverCallback[] = [];
    const disconnected = vi.fn();
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(callback: IntersectionObserverCallback) {
          callbacks.push(callback);
        }
        observe() {}
        disconnect = disconnected;
      },
    );
    const send = vi.fn();
    const node = {} as Element;
    const view = (isIntersecting: boolean) =>
      callbacks[0]([{ isIntersecting }] as never, {} as never);

    observePreviewWarming(false, node, "button", send)();
    expect(callbacks).toHaveLength(0);
    const stop = observePreviewWarming(true, node, "button", send);
    view(false);
    expect(send).not.toHaveBeenCalled();
    view(true);
    expect(send).toHaveBeenCalledExactlyOnceWith({
      type: "GuiPreviewWarmMessage",
      uuid: "button",
    });
    expect(disconnected).toHaveBeenCalled();
    stop();
  });
});
