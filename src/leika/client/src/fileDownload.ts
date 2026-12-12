import { createElement } from "react";

import { warmMarkdownBlob } from "./components/markdownDocument";
import { toast } from "./components/ui/toast";
import {
  abortFilePreviewTransfer,
  acceptFilePreview,
  noteReloadStarted,
  previewKindFor,
  receiveFilePreviewPart,
  reloadFilePreview,
  resolveFilePreview,
  warmedContents,
  warmFilePreview,
} from "./filePreview";
import type {
  FileTransferAbort,
  FileTransferPart,
  FileTransferStartDownload,
} from "./WebsocketMessages";

/** How long a saved file's URL outlives the click that saves it: Firefox and
 * Safari read the file after the click has returned. */
const SAVE_URL_REVOKE_DELAY_MS = 1_000;

type Download = {
  metadata: FileTransferStartDownload;
  parts: Uint8Array<ArrayBuffer>[];
};

/** One connection's downloads in progress. The server sends a transfer's
 * parts in order after its start, on the one socket. */
export class FileDownloads {
  private readonly partial = new Map<string, Download>();

  /** Take one message, answering with the file once its last part is in. */
  accept(
    message: FileTransferStartDownload | FileTransferPart,
  ): (Download & { blob: Blob }) | null {
    let download = this.partial.get(message.transfer_uuid);
    if (message.type === "FileTransferStartDownload") {
      download = { metadata: message, parts: [] };
      this.partial.set(message.transfer_uuid, download);
    } else if (download === undefined) return null;
    else download.parts.push(message.content);
    const { metadata, parts } = download;
    if (parts.length < metadata.part_count) return null;
    this.partial.delete(metadata.transfer_uuid);
    const blob = new Blob(parts, { type: metadata.mime_type });
    return { ...download, blob };
  }

  /** Forget a transfer the server aborted, answering with what it was. */
  abort(transferUuid: string): FileTransferStartDownload | null {
    const download = this.partial.get(transferUuid);
    this.partial.delete(transferUuid);
    return download?.metadata ?? null;
  }

  /** Forget every partial transfer when its connection ends. */
  reset(): void {
    this.partial.clear();
  }
}

/** Process one download message from the server at `server`: assemble the
 * file, then hand it to whoever asked for it -- a preview, the warm cache, a
 * save, or a link. */
export function handleFileDownloadMessage(
  message: FileTransferStartDownload | FileTransferPart | FileTransferAbort,
  downloads: FileDownloads,
  server: string,
): void {
  if (message.type === "FileTransferAbort") {
    const metadata = downloads.abort(message.transfer_uuid);
    console.error(
      `File transfer ${message.transfer_uuid} was aborted: ${message.reason}`,
    );
    if (metadata !== null)
      abortFilePreviewTransfer(
        metadata.transfer_uuid,
        metadata.disposition === "reload" ? metadata.source_uuid : null,
      );
    return;
  }
  if (message.type === "FileTransferPart") {
    if (message.part_index === 0)
      receiveFilePreviewPart(message.transfer_uuid, message.content);
  } else if (message.disposition === "preview") {
    // The button's click already opened the popup; this fills it in, and
    // cannot reopen a dismissed one.
    acceptFilePreview({
      id: message.transfer_uuid,
      filename: message.filename,
      mimeType: message.mime_type,
      sizeBytes: message.size_bytes,
      contents: warmedContents(
        message.source_uuid,
        message.filename,
        message.source_version,
      ),
      sourceUuid: message.source_uuid,
      sourceVersion: message.source_version,
    });
  } else if (message.disposition === "reload") {
    noteReloadStarted(message.source_uuid!);
  }

  const file = downloads.accept(message);
  if (file === null) return;
  const { metadata, blob } = file;
  const { filename, transfer_uuid: transferUuid } = metadata;
  // A warm file or a reload always names the preview button it answers.
  const sourceUuid = metadata.source_uuid!;

  if (metadata.disposition === "warm") {
    // Held for the preview a press would open; a Markdown document is
    // readied the rest of the way while the reader is elsewhere.
    warmFilePreview(sourceUuid, filename, metadata.source_version, blob);
    if (previewKindFor(metadata.mime_type, filename) === "markdown")
      warmMarkdownBlob(blob, server);
    return;
  }

  const url = URL.createObjectURL(blob);
  switch (metadata.disposition) {
    case "save": {
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), SAVE_URL_REVOKE_DELAY_MS);
      return;
    }
    case "reload":
      reloadFilePreview({
        sourceUuid,
        filename,
        mimeType: metadata.mime_type,
        sizeBytes: metadata.size_bytes,
        contents: { url, blob },
        sourceVersion: metadata.source_version,
      });
      return;
    case "preview":
      // The dialog owns the URL until it closes; resolveFilePreview releases
      // a URL that arrives after it closed.
      resolveFilePreview(transferUuid, { url, blob });
      return;
    case "link":
      // The URL lives as long as the toast, which therefore stays until
      // dismissed rather than revoking a link nobody has clicked yet.
      toast.add({
        id: transferUuid,
        title: filename,
        description: createElement(
          "a",
          {
            href: url,
            download: filename,
            className: "font-medium underline underline-offset-4",
          },
          "Save file",
        ),
        timeout: 0,
        data: { closeButton: true },
        onRemove: () => URL.revokeObjectURL(url),
      });
      return;
  }
}
