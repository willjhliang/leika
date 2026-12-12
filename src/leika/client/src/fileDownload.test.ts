import { afterEach, describe, expect, it, vi } from "vitest";

import { toast } from "./components/ui/toast";
import { FileDownloads, handleFileDownloadMessage } from "./fileDownload";
import {
  filePreviewStore,
  openFilePreview,
  reloadIsOnItsWay,
  requestFilePreview,
  resetFilePreviewState,
} from "./filePreview";
import type {
  FileTransferAbort,
  FileTransferPart,
  FileTransferStartDownload,
} from "./WebsocketMessages";

const start = (
  overrides: Partial<FileTransferStartDownload> = {},
): FileTransferStartDownload => ({
  type: "FileTransferStartDownload",
  disposition: "save",
  transfer_uuid: "transfer",
  filename: "file.bin",
  mime_type: "application/octet-stream",
  part_count: 2,
  size_bytes: 3,
  source_uuid: null,
  source_version: null,
  ...overrides,
});

const part = (
  index: number,
  bytes: number[],
  transferUuid = "transfer",
): FileTransferPart => ({
  type: "FileTransferPart",
  transfer_uuid: transferUuid,
  part_index: index,
  content: new Uint8Array(bytes),
});

const abort = (transferUuid = "transfer"): FileTransferAbort => ({
  type: "FileTransferAbort",
  transfer_uuid: transferUuid,
  reason: "gone",
});

const bytesOf = async (blob: Blob | undefined) => [
  ...new Uint8Array(await blob!.arrayBuffer()),
];

const markdown = { filename: "notes.md", mime_type: "text/markdown" };
const preview = { ...markdown, source_uuid: "button", source_version: "1" };

afterEach(() => {
  resetFilePreviewState();
  vi.restoreAllMocks();
});

describe("FileDownloads", () => {
  it("joins a transfer's parts into one typed Blob when the last arrives", async () => {
    const downloads = new FileDownloads();
    expect(downloads.accept(start())).toBeNull();
    expect(downloads.accept(part(0, [1, 2]))).toBeNull();
    const file = downloads.accept(part(1, [3]));
    expect(file?.metadata).toEqual(start());
    expect(file?.blob.type).toBe("application/octet-stream");
    expect(await bytesOf(file?.blob)).toEqual([1, 2, 3]);
    // Completed, aborted and reset transfers are forgotten.
    expect(downloads.accept(part(2, [4]))).toBeNull();
    expect(
      await bytesOf(downloads.accept(start({ part_count: 0 }))?.blob),
    ).toEqual([]);
    downloads.accept(start());
    expect(downloads.abort("transfer")).toEqual(start());
    expect(downloads.abort("transfer")).toBeNull();
    expect(downloads.accept(part(0, [1]))).toBeNull();
    downloads.accept(start({ part_count: 1 }));
    downloads.reset();
    expect(downloads.accept(part(0, [1]))).toBeNull();
  });
});

const SERVER = "ws://leika.test";

describe("handleFileDownloadMessage", () => {
  it("keeps a download link's toast, and its URL, until dismissed", () => {
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:link");
    const revoke = vi.spyOn(URL, "revokeObjectURL");
    const add = vi.spyOn(toast, "add");
    handleFileDownloadMessage(
      start({ disposition: "link", part_count: 0, filename: "signal.csv" }),
      new FileDownloads(),
      SERVER,
    );
    const options = add.mock.calls[0][0];
    expect(options).toMatchObject({
      id: "transfer",
      title: "signal.csv",
      timeout: 0,
      data: { closeButton: true },
    });
    expect(revoke).not.toHaveBeenCalled();
    options.onRemove!();
    expect(revoke).toHaveBeenCalledWith("blob:link");
  });

  it("fills the preview its click opened once the last part arrives", async () => {
    const downloads = new FileDownloads();
    requestFilePreview("button", "Notes");
    handleFileDownloadMessage(
      start({ ...preview, disposition: "preview" }),
      downloads,
      SERVER,
    );
    handleFileDownloadMessage(part(0, [1]), downloads, SERVER);
    expect(filePreviewStore.snapshot()?.contents).toBeNull();
    handleFileDownloadMessage(part(1, [2]), downloads, SERVER);
    const contents = filePreviewStore.snapshot()?.contents;
    expect(contents?.blob.type).toBe("text/markdown");
    expect(await bytesOf(contents?.blob)).toEqual([1, 2]);
  });

  it("unwinds an empty preview and a pending reload when the server aborts", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const downloads = new FileDownloads();
    requestFilePreview("button", "Notes");
    handleFileDownloadMessage(
      start({ ...preview, disposition: "preview", part_count: 1 }),
      downloads,
      SERVER,
    );
    handleFileDownloadMessage(abort(), downloads, SERVER);
    expect(filePreviewStore.snapshot()).toBeNull();
    // The aborted transfer's late part has nothing left to join.
    handleFileDownloadMessage(part(0, [1]), downloads, SERVER);
    expect(filePreviewStore.snapshot()).toBeNull();

    openFilePreview({
      id: "visible",
      filename: "notes.md",
      mimeType: "text/markdown",
      sizeBytes: 1,
      contents: null,
      sourceUuid: "button",
      sourceVersion: "1",
    });
    handleFileDownloadMessage(
      start({ ...preview, disposition: "reload", transfer_uuid: "reload" }),
      downloads,
      SERVER,
    );
    expect(reloadIsOnItsWay("button")).toBe(true);
    handleFileDownloadMessage(abort("reload"), downloads, SERVER);
    expect(reloadIsOnItsWay("button")).toBe(false);
  });
});
