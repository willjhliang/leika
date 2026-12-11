import { afterEach, describe, expect, it, vi } from "vitest";

import {
  FILE_UPLOAD_CHUNK_SIZE_BYTES as CHUNK,
  FileUploadError,
  FileUploads,
  sendFileUpload,
} from "./fileUpload";
import type { Message } from "./WebsocketMessages";

/** A file that counts its reads, and an upload of it in flight. */
function harness(size: number, signal?: AbortSignal) {
  const file = {
    name: "upload.bin",
    size,
    reads: 0,
    slice: (start: number, end: number) => ({
      arrayBuffer: async () => {
        file.reads += 1;
        return new ArrayBuffer(Math.min(end, size) - start);
      },
    }),
  };
  const sent: Message[] = [];
  const uploads = new FileUploads();
  const upload = sendFileUpload(
    file as unknown as File,
    "upload-button",
    "transfer",
    (message) => sent.push(message),
    uploads,
    { ackTimeoutMs: 100, signal },
  );
  const ack = (transferredBytes: number) =>
    uploads.acceptAck({
      type: "FileTransferPartAck",
      source_component_uuid: "upload-button",
      transfer_uuid: "transfer",
      transferred_bytes: transferredBytes,
      total_bytes: size,
    });
  const types = () => sent.map((message) => message.type);
  return { file, sent, types, uploads, upload, ack };
}

const nextTurn = async () => {
  await Promise.resolve();
  await Promise.resolve();
};

describe("sendFileUpload", () => {
  afterEach(() => vi.useRealTimers());

  it("waits for authorization and every acknowledgement before reading again", async () => {
    const { file, sent, types, upload, ack } = harness(CHUNK + 1);
    expect(types()).toEqual(["FileTransferStartUpload"]);
    expect(file.reads).toBe(0);

    expect(ack(0)).toBe("upload-button");
    await nextTurn();
    expect(file.reads).toBe(1);
    expect(types()).toEqual(["FileTransferStartUpload", "FileTransferPart"]);

    ack(CHUNK);
    await nextTurn();
    expect(file.reads).toBe(2);
    expect(sent.at(-1)).toMatchObject({ part_index: 1 });
    expect((sent.at(-1) as { content: Uint8Array }).content.byteLength).toBe(1);

    ack(CHUNK + 1);
    await expect(upload).resolves.toBeUndefined();
    // A finished upload no longer claims the server's replies.
    expect(ack(CHUNK + 1)).toBeNull();
  });

  it.each([
    {
      ending: "a server abort",
      end: ({ uploads }: ReturnType<typeof harness>) =>
        expect(
          uploads.acceptAbort({
            type: "FileTransferAbort",
            transfer_uuid: "transfer",
            reason: "Upload exceeds the 64 MiB limit.",
          }),
        ).toBe(true),
      message: "Upload exceeds the 64 MiB limit.",
    },
    {
      ending: "a connection change",
      end: ({ uploads }: ReturnType<typeof harness>) =>
        uploads.reset("The connection changed during the upload."),
      message: "connection changed",
    },
  ])("stops on $ending, reading and sending nothing more", async (row) => {
    const run = harness(CHUNK + 1);
    run.ack(0);
    await nextTurn();
    row.end(run);
    await expect(run.upload).rejects.toThrow(row.message);
    expect(run.file.reads).toBe(1);
    // The server already let the transfer go, so there is nothing to abort.
    expect(run.types().at(-1)).toBe("FileTransferPart");
  });

  it("times out authorization and aborts without reading the file", async () => {
    vi.useFakeTimers();
    const { file, types, upload } = harness(1);
    const result = upload.catch((error: unknown) => error);
    await vi.advanceTimersByTimeAsync(100);
    const error = await result;
    expect(error).toBeInstanceOf(FileUploadError);
    expect((error as Error).message).toContain("did not acknowledge");
    expect(file.reads).toBe(0);
    expect(types().at(-1)).toBe("FileTransferAbort");
  });

  it("cancels quietly, telling the server to let the transfer go", async () => {
    const abort = new AbortController();
    const { types, upload } = harness(1, abort.signal);
    abort.abort();
    await expect(upload).rejects.toMatchObject({ visible: false });
    expect(types().at(-1)).toBe("FileTransferAbort");
  });
});
