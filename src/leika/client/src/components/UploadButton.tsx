import * as React from "react";

import { Progress } from "@/components/ui/progress";
import { useViewer } from "../ViewerContext";
import { GuiUploadButtonMessage } from "../WebsocketMessages";
import { FileUploadError, sendFileUpload } from "../fileUpload";
import { randomUuid } from "../utils/randomUuid";
import { GuiButton, GuiButtonRow, IconHtml } from "./common";
import { HoverScrollText } from "./HoverScrollText";

export default function UploadButtonComponent({
  uuid,
  props: {
    disabled,
    hint,
    color,
    mime_type: mimeType,
    _icon_html: iconHtml,
    label,
    text,
  },
}: GuiUploadButtonMessage) {
  const viewer = useViewer();
  const inputRef = React.useRef<HTMLInputElement>(null);
  const abortRef = React.useRef<AbortController | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  // Enabled again, the button no longer shows why an upload stopped.
  const [wasDisabled, setWasDisabled] = React.useState(disabled);
  if (wasDisabled !== disabled) {
    setWasDisabled(disabled);
    if (!disabled) setError(null);
  }
  // Present until the sender has released the transfer, past its ack: an
  // empty file is at 100% from the start and must still read as uploading.
  const upload = viewer.useGui((state) => state.uploadsInProgress[uuid]);
  React.useEffect(() => () => abortRef.current?.abort(), []);
  // The bar shows only once an upload has taken 200ms, so a quick one never
  // flashes it or moves the rows below.
  const uploading = upload !== undefined;
  const [slow, setSlow] = React.useState(false);
  React.useEffect(() => {
    if (!uploading) return;
    const timer = setTimeout(() => setSlow(true), 200);
    return () => {
      clearTimeout(timer);
      setSlow(false);
    };
  }, [uploading]);

  const start = async (file: File) => {
    abortRef.current?.abort();
    const abort = new AbortController();
    abortRef.current = abort;
    const transferUuid = randomUuid();
    setError(null);
    viewer.guiActions.updateUploadState({
      componentId: uuid,
      transferUuid,
      uploadedBytes: 0,
      totalBytes: file.size,
      filename: file.name,
    });
    try {
      // A send after the connection has changed is dropped, and the change
      // itself fails the upload through `uploads.reset()`.
      await sendFileUpload(
        file,
        uuid,
        transferUuid,
        viewer.mutable.current.sendMessage,
        viewer.mutable.current.uploads,
        { signal: abort.signal },
      );
    } catch (cause) {
      const failure =
        cause instanceof FileUploadError
          ? cause
          : new FileUploadError("Could not upload the file. Try again.", false);
      if (failure.visible && !abort.signal.aborted) setError(failure.message);
    } finally {
      if (abortRef.current === abort) abortRef.current = null;
      viewer.guiActions.clearUploadState(uuid, transferUuid);
    }
  };

  return (
    <>
      <input
        type="file"
        hidden
        accept={mimeType}
        ref={inputRef}
        onChange={(event) => {
          const file = event.currentTarget.files?.[0];
          if (file !== undefined) void start(file);
        }}
      />
      <GuiButtonRow {...{ uuid, label, hint, disabled }}>
        {(button) => (
          <GuiButton
            {...button}
            color={color}
            className="w-full"
            onClick={() => {
              inputRef.current!.value = "";
              inputRef.current!.click();
            }}
            disabled={disabled || uploading}
          >
            {iconHtml === null ? null : <IconHtml html={iconHtml} />}
            <HoverScrollText>{text}</HoverScrollText>
          </GuiButton>
        )}
      </GuiButtonRow>
      {upload === undefined || !slow ? null : (
        <Progress
          aria-label={`Uploading ${upload.filename}`}
          value={
            upload.totalBytes === 0
              ? 100
              : (100 * upload.uploadedBytes) / upload.totalBytes
          }
          className="mt-2"
        />
      )}
      {error === null ? null : (
        <p
          role="alert"
          className="mt-1 text-xs text-destructive"
          data-leika-upload-error
        >
          {error}
        </p>
      )}
    </>
  );
}
