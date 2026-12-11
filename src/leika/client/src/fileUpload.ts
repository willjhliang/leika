import type {
  FileTransferAbort,
  FileTransferPartAck,
  Message,
} from "./WebsocketMessages";

export const FILE_UPLOAD_CHUNK_SIZE_BYTES = 512 * 1024;
const ACK_TIMEOUT_MS = 30_000;

/** A failed upload, and whether the server still holds the transfer and
 * should be asked to let it go. */
export class FileUploadError extends Error {
  constructor(
    message: string,
    readonly notifyServer: boolean,
    readonly visible = true,
  ) {
    super(message);
  }
}

type Upload = {
  componentUuid: string;
  /** Settles the sender's wait for the next acknowledgement. */
  waiter: ((error?: FileUploadError) => void) | null;
  /** Why the upload ended early; every later wait fails with it. */
  failure: FileUploadError | null;
};

function settle(upload: Upload, error?: FileUploadError): void {
  const waiter = upload.waiter;
  upload.waiter = null;
  waiter?.(error);
}

function fail(upload: Upload, error: FileUploadError): void {
  if (upload.failure !== null) return;
  upload.failure = error;
  settle(upload, error);
}

/** One connection's uploads in flight, to route the server's replies to. */
export class FileUploads {
  readonly inFlight = new Map<string, Upload>();

  /** Let an upload send its next part, answering with its control's ID. */
  acceptAck(message: FileTransferPartAck): string | null {
    const upload = this.inFlight.get(message.transfer_uuid);
    if (upload === undefined) return null;
    settle(upload);
    return upload.componentUuid;
  }

  /** Stop the upload a server abort names; false when it names none. */
  acceptAbort(message: FileTransferAbort): boolean {
    const upload = this.inFlight.get(message.transfer_uuid);
    if (upload === undefined) return false;
    const reason = message.reason || "The server stopped the upload.";
    fail(upload, new FileUploadError(reason, false));
    return true;
  }

  /** Fail every upload of a connection that is being replaced. */
  reset(reason: string): void {
    for (const upload of this.inFlight.values())
      fail(upload, new FileUploadError(reason, false));
  }
}

/** Send one file on the connection whose sender is passed in. The server
 * authorizes the size with a first acknowledgement; then each part is read
 * and sent only once the one before it is acknowledged. */
export async function sendFileUpload(
  file: File,
  componentUuid: string,
  transferUuid: string,
  sendMessage: (message: Message) => void,
  uploads: FileUploads,
  {
    signal,
    ackTimeoutMs = ACK_TIMEOUT_MS,
  }: { signal?: AbortSignal; ackTimeoutMs?: number } = {},
): Promise<void> {
  const upload: Upload = { componentUuid, waiter: null, failure: null };
  uploads.inFlight.set(transferUuid, upload);
  const cancel = () =>
    fail(upload, new FileUploadError("Upload cancelled.", true, false));
  signal?.addEventListener("abort", cancel, { once: true });
  const acknowledged = () =>
    new Promise<void>((resolve, reject) => {
      if (upload.failure !== null) return reject(upload.failure);
      const timeout = setTimeout(() => {
        const message = "The server did not acknowledge the upload.";
        fail(upload, new FileUploadError(message, true));
      }, ackTimeoutMs);
      upload.waiter = (error) => {
        clearTimeout(timeout);
        if (error === undefined) resolve();
        else reject(error);
      };
    });

  try {
    sendMessage({
      type: "FileTransferStartUpload",
      transfer_uuid: transferUuid,
      source_component_uuid: componentUuid,
      filename: file.name,
      size_bytes: file.size,
    });
    await acknowledged();
    const chunk = FILE_UPLOAD_CHUNK_SIZE_BYTES;
    for (let start = 0; start < file.size; start += chunk) {
      const bytes = await file.slice(start, start + chunk).arrayBuffer();
      sendMessage({
        type: "FileTransferPart",
        source_component_uuid: componentUuid,
        transfer_uuid: transferUuid,
        part_index: start / chunk,
        content: new Uint8Array(bytes),
      });
      await acknowledged();
    }
  } catch (cause) {
    const error =
      cause instanceof FileUploadError
        ? cause
        : new FileUploadError("The file could not be uploaded.", true);
    if (error.notifyServer)
      sendMessage({
        type: "FileTransferAbort",
        transfer_uuid: transferUuid,
        reason: error.message,
      });
    throw error;
  } finally {
    signal?.removeEventListener("abort", cancel);
    uploads.inFlight.delete(transferUuid);
  }
}
