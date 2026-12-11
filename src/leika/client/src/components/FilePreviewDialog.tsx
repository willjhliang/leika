import { PreviewImageSourcesContext } from "../previewImageSources";
import {
  DownloadIcon,
  FileIcon,
  RefreshCwIcon,
  TableOfContentsIcon,
} from "lucide-react";
import * as React from "react";

import { Spinner } from "@/components/ui/spinner";
import { cn } from "@/lib/utils";
import {
  GUI_MESSAGE_THROTTLE_MS,
  useThrottledMessageSender,
} from "../WebsocketUtils";
import {
  beginFilePreviewScroll,
  closeFilePreview,
  filePreviewStore,
  filePreviewWatchStore,
  fileTextPreviewAllowed,
  FILE_PREVIEW_LEAD_CHARS,
  FILE_TEXT_PREVIEW_MAX_BYTES,
  finishFilePreviewScroll,
  formatBytes,
  isMediaKind,
  isReadingKind,
  previewKindFor,
  previewMemoryKey,
  reloadIsOnItsWay,
  type FileContents,
  type FilePreview,
  type PreviewKind,
} from "../filePreview";
import {
  contentsOf,
  MARKDOWN_RENDER_MAX_SOURCE_BYTES,
  type RenderedDocument,
} from "../markdown";
import {
  cachedPreviewText,
  markdownRenderAllowed,
  rememberPreviewText,
} from "./markdownDocument";
import { usePreviewMarkdown } from "./usePreviewMarkdown";
import { MarkdownRenderer } from "./MarkdownRenderer";
import { MediaImage } from "./MediaImage";
import { MediaPreview, PreviewCorner } from "./MediaPreview";
import {
  mediaPreviewWidth,
  previewMediaClassName,
  type MediaSize,
} from "./mediaPreviewSize";
import { usePreviewContents, usePreviewFullscreen } from "./previewFlags";

/** Read a textual blob once `enabled`. The caller enables it only after the
 * popup has painted: a transition alone does not keep synchronous Markdown
 * parsing from running before the loading state is drawn. */
function useBlobText(
  blob: Blob | null,
  enabled: boolean,
  continuityKey: string,
): string | null {
  const cached = blob === null ? null : cachedPreviewText(blob);
  const [read, setRead] = React.useState<{
    continuityKey: string;
    text: string;
  } | null>(null);
  React.useEffect(() => {
    if (cached !== null) {
      // Keep this text as the continuity fallback while a later Blob decodes.
      setRead({ continuityKey, text: cached });
      return;
    }
    if (!enabled || blob === null || !fileTextPreviewAllowed(blob.size)) {
      setRead(null);
      return;
    }
    // A new Blob for the same document keeps the old text until it decodes,
    // preserving the frame's scroll range; another file or viewer cannot.
    setRead((current) =>
      current?.continuityKey === continuityKey ? current : null,
    );
    let cancelled = false;
    void blob.text().then((text) => {
      if (cancelled) return;
      rememberPreviewText(blob, text);
      React.startTransition(() => setRead({ continuityKey, text }));
    });
    return () => {
      cancelled = true;
    };
  }, [blob, cached, continuityKey, enabled]);
  // Hides the old text synchronously if the dialog changes file or viewer.
  if (cached !== null) return cached;
  return enabled &&
    blob !== null &&
    fileTextPreviewAllowed(blob.size) &&
    read?.continuityKey === continuityKey
    ? read.text
    : null;
}

/** Fallback for file types without an in-browser viewer. */
function UnsupportedPreview({
  filename,
  mimeType,
  sizeBytes,
}: {
  filename: string;
  mimeType: string;
  sizeBytes: number;
}) {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-3 px-6 text-center">
      <FileIcon className="text-muted-foreground size-10" />
      <div>
        <p className="text-sm font-medium break-all">{filename}</p>
        <p className="text-muted-foreground text-xs">
          {mimeType} &middot; {formatBytes(sizeBytes)}
        </p>
      </div>
      <p className="text-muted-foreground max-w-sm text-xs">
        There is no viewer for this kind of file. Download it, with the button
        above, to open it in something that knows how.
      </p>
    </div>
  );
}

/** Reload, which spins while the answer is on its way: a reload of an
 * unchanged file otherwise looks like nothing happening. An answer lets the
 * current turn finish (`animationiteration`) rather than stopping mid-turn. */
function ReloadCorner({
  disabled,
  reloading,
  onReload,
}: {
  disabled: boolean;
  reloading: boolean;
  onReload: () => void;
}) {
  const [turning, setTurning] = React.useState(false);
  return (
    <PreviewCorner
      hint="Reload"
      offset="right-26"
      disabled={disabled}
      onClick={() => {
        setTurning(true);
        onReload();
      }}
      data-leika-preview-reload
    >
      <RefreshCwIcon
        className={cn(turning && "animate-spin")}
        onAnimationIteration={() => {
          if (!reloading) setTurning(false);
        }}
      />
    </PreviewCorner>
  );
}

/** How long a pressed reload spins before giving up on an answer. */
const RELOAD_GIVE_UP_MS = 10_000;

/** The reading column: a 65ch measure the document's blocks keep to (tables
 * may take the full width), at 15px, since a preview has no inputs to line up
 * with. Markdown sizes everything in `em` from here. */
function ReadingColumn({ children }: { children: React.ReactNode }) {
  return (
    <div
      className="w-full px-2 text-[0.9375rem]"
      style={{ "--measure": "65ch" } as React.CSSProperties}
    >
      {children}
    </div>
  );
}

/** The wait for the file, or for a document to be read out of it. Carries
 * its own height where media has no frame. */
function PendingBody() {
  return (
    <div className="flex h-full min-h-40 items-center justify-center">
      <Spinner className="text-muted-foreground size-6" />
    </div>
  );
}

function PreviewLimit({
  filename,
  limit,
}: {
  filename: string;
  limit: string;
}) {
  return (
    <div
      role="status"
      className="flex h-full min-h-40 items-center justify-center px-6 text-center"
    >
      <p className="text-muted-foreground max-w-sm text-sm">
        {filename} is over the {limit} limit. Download it with the button above
        to read the complete file.
      </p>
    </div>
  );
}

const MIB = 1024 * 1024;

/** Render the file, in the frame a document gets and media does not. */
function PreviewBody({
  kind,
  preview,
  text,
  showContents,
  document,
  imageSize,
  onImageSize,
}: {
  kind: PreviewKind;
  preview: FilePreview;
  /** The file as writing, or null while it is still being read. */
  text: string | null;
  showContents: boolean;
  document: RenderedDocument | null;
  imageSize: MediaSize | null;
  onImageSize: (size: MediaSize) => void;
}) {
  const { filename, mimeType, sizeBytes } = preview;
  const url = preview.contents?.url;
  const [fullscreen] = usePreviewFullscreen(previewMemoryKey(preview));

  switch (kind) {
    case "image":
      return (
        <MediaImage
          src={url}
          alt={filename}
          width={imageSize?.width}
          height={imageSize?.height}
          className={previewMediaClassName(fullscreen)}
          onSize={onImageSize}
        />
      );
    case "video":
      return (
        <video
          src={url}
          controls
          className={previewMediaClassName(fullscreen)}
        />
      );
    case "audio":
      return <audio src={url} controls className="block w-full" />;
    case "pdf":
      // Browsers without a PDF viewer render the fallback children.
      return (
        <object
          data={url}
          type="application/pdf"
          className="h-full w-full rounded-lg"
        >
          <UnsupportedPreview
            filename={filename}
            mimeType={mimeType}
            sizeBytes={sizeBytes}
          />
        </object>
      );
    case "markdown":
      if (document === null) return <PendingBody />;
      return (
        <ReadingColumn>
          <MarkdownRenderer contents={showContents} document={document} />
        </ReadingColumn>
      );
    case "prose":
      if (text === null) return <PendingBody />;
      return (
        <ReadingColumn>
          {/* Unrendered writing: monospace, wrapped, holding the measure. */}
          <pre className="mx-auto max-w-[var(--measure)] font-mono text-[0.85em] leading-[1.5] whitespace-pre-wrap">
            {text}
          </pre>
        </ReadingColumn>
      );
    case "text":
      if (text === null) return <PendingBody />;
      return (
        // Data and source keep their lines, scrolling horizontally.
        <pre className="bg-muted/40 min-h-full w-full overflow-x-auto rounded-lg p-4 font-mono text-xs whitespace-pre">
          {text}
        </pre>
      );
    case "unsupported":
      return (
        <UnsupportedPreview
          filename={filename}
          mimeType={mimeType}
          sizeBytes={sizeBytes}
        />
      );
  }
}

/** How often an open preview asks whether its file changed. Asking from the
 * browser means a closed or crashed tab simply stops; only a changed file
 * costs bytes. */
const WATCH_INTERVAL_MS = 1000;

/** Mount point for previews, one per app: turns the dialog's watching and
 * reloading into server messages. */
export function FilePreviewHost() {
  const preview = React.useSyncExternalStore(
    filePreviewStore.subscribe,
    filePreviewStore.snapshot,
    filePreviewStore.snapshot,
  );
  const watchTarget = React.useSyncExternalStore(
    filePreviewWatchStore.subscribe,
    filePreviewWatchStore.snapshot,
    filePreviewWatchStore.snapshot,
  );
  const { send } = useThrottledMessageSender(GUI_MESSAGE_THROTTLE_MS);
  const sourceUuid = watchTarget?.sourceUuid ?? null;
  const version = watchTarget?.sourceVersion ?? null;

  React.useEffect(() => {
    // No version: bytes, or a function only a press may call again.
    if (sourceUuid === null || version === null) return;
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      // The version is not advanced until the last answer lands, so asking
      // now would fetch the same file twice.
      if (reloadIsOnItsWay(sourceUuid)) return;
      send({ type: "GuiPreviewWatchMessage", uuid: sourceUuid, version });
    }, WATCH_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [sourceUuid, version, send]);

  const reload = React.useCallback(() => {
    if (sourceUuid === null) return;
    // Uncoalesced: two presses are two asks.
    send(
      { type: "GuiPreviewReloadMessage", uuid: sourceUuid },
      { coalesce: false },
    );
  }, [sourceUuid, send]);

  if (preview === null) return null;
  return (
    <FilePreviewDialog
      // Remount stateful media viewers for each transfer.
      key={preview.id}
      preview={preview}
      onClose={() => closeFilePreview(preview.id)}
      onReload={sourceUuid === null ? undefined : reload}
    />
  );
}

/** A writing preview takes the window's height, with the frame filling what
 * the title leaves (a frame sized by hand-counted chrome came out a few
 * pixels off and made the dialog scroll too). Media has no frame; a PDF or
 * card gets a shorter fixed one. */
const READING_HEIGHT = "calc(100dvh - 2rem)";
const FITTED_FRAME_HEIGHT = "h-[70dvh]";
const DOCUMENT_WIDTH = "min(72rem, calc(100vw - 2rem))";

/** A file, in the popup its kind calls for: media at its own size, anything
 * else in a fixed frame. The kind is known from the first message, so the
 * popup has its final shape from the click. */
function FilePreviewDialog({
  preview,
  onClose,
  onReload,
}: {
  preview: FilePreview;
  onClose: () => void;
  /** Absent for a file a script sent, which has nothing to ask again. */
  onReload?: () => void;
}) {
  const kind = previewKindFor(preview.mimeType, preview.filename);
  const memoryKey = previewMemoryKey(preview);
  const media = isMediaKind(kind);
  // Only a picture reports a size; audio and video open at the floor.
  const [imageSize, setImageSize] = React.useState<MediaSize | null>(null);
  const [fullscreen] = usePreviewFullscreen(memoryKey);
  const [readingFrame, setReadingFrame] = React.useState<HTMLDivElement | null>(
    null,
  );

  React.useEffect(() => {
    const frame = readingFrame;
    if (frame === null) return;
    const id = preview.id;
    // `scrollend` does not bubble, so listen on the scrolling frame. One
    // `scroll` listener per gesture keeps scroll frames out of JavaScript.
    if (!Reflect.has(frame, "onscrollend")) return;

    const start = () => beginFilePreviewScroll(id);
    const finish = () => {
      finishFilePreviewScroll(id);
      frame.addEventListener("scroll", start, {
        once: true,
        passive: true,
      });
    };
    frame.addEventListener("scroll", start, {
      once: true,
      passive: true,
    });
    frame.addEventListener("scrollend", finish);
    return () => {
      frame.removeEventListener("scroll", start);
      frame.removeEventListener("scrollend", finish);
    };
  }, [preview.id, readingFrame]);

  // Read here rather than in the body: the contents toggle in the corner
  // depends on what the document holds.
  const textual = kind === "text" || kind === "prose" || kind === "markdown";
  const textBlob = preview.contents?.blob ?? null;
  const textContinuityKey = `${memoryKey}\0${preview.filename}\0${kind}`;
  const [paintedTextKey, setPaintedTextKey] = React.useState<string | null>(
    null,
  );
  React.useEffect(() => {
    if (!textual || readingFrame === null) return;
    // From the mounted portal (Base UI may mount it a commit later), two
    // frames give the browser a paint of the spinner before text work.
    let frame = requestAnimationFrame(() => {
      frame = requestAnimationFrame(() => setPaintedTextKey(textContinuityKey));
    });
    return () => cancelAnimationFrame(frame);
  }, [readingFrame, textual, textContinuityKey]);
  const completeText = useBlobText(
    textBlob,
    textual &&
      paintedTextKey === textContinuityKey &&
      (kind !== "markdown" ||
        (textBlob !== null && markdownRenderAllowed(textBlob.size))),
    textContinuityKey,
  );
  const lead =
    preview.textLead ?? completeText?.slice(0, FILE_PREVIEW_LEAD_CHARS) ?? null;
  const stream = preview.textStream;
  const streamedText =
    stream !== undefined &&
    (preview.transferId === null ||
      stream.sourceVersion === preview.sourceVersion)
      ? stream.text
      : null;
  const text = completeText ?? streamedText ?? lead;
  const {
    document,
    error: markdownError,
    finishMounting,
  } = usePreviewMarkdown(
    kind === "markdown" ? text : null,
    kind === "markdown" ? lead : null,
    textContinuityKey,
    completeText !== null || stream?.complete === true,
    completeText !== null,
  );
  const listed = React.useMemo(
    () => (document === null ? [] : contentsOf(document.headings)),
    [document],
  );
  const [contentsWanted, setContentsWanted] = usePreviewContents(memoryKey);
  // The remembered wish survives an edit that removes the headings.
  const showContents = contentsWanted && listed.length > 0;

  // The spin lasts until the contents it was pressed on are replaced.
  const [asked, setAsked] = React.useState<FileContents | null>(null);
  const reloading = asked !== null && asked === preview.contents;
  React.useEffect(() => {
    if (!reloading) return;
    // A button removed while its preview is open never answers.
    const timer = window.setTimeout(() => setAsked(null), RELOAD_GIVE_UP_MS);
    return () => window.clearTimeout(timer);
  }, [reloading]);

  const imageSources = streamedText === null ? undefined : stream?.imageSources;
  const imageContext = React.useMemo(
    () => ({ sources: imageSources, pending: completeText === null }),
    [imageSources, completeText],
  );

  const body =
    preview.contents === null && (!textual || text === null) ? (
      <PendingBody />
    ) : (
      <>
        <PreviewImageSourcesContext.Provider value={imageContext}>
          <PreviewBody
            kind={kind}
            preview={preview}
            text={text}
            showContents={showContents}
            document={document}
            imageSize={imageSize}
            onImageSize={setImageSize}
          />
        </PreviewImageSourcesContext.Provider>
        {kind === "markdown" && !markdownRenderAllowed(preview.sizeBytes) ? (
          <PreviewLimit
            filename={preview.filename}
            limit={`${MARKDOWN_RENDER_MAX_SOURCE_BYTES / MIB} MiB in-browser markdown render`}
          />
        ) : textual && !fileTextPreviewAllowed(preview.sizeBytes) ? (
          <PreviewLimit
            filename={preview.filename}
            limit={`${FILE_TEXT_PREVIEW_MAX_BYTES / MIB} MiB in-browser text preview`}
          />
        ) : markdownError !== null ? (
          <p role="status" className="text-muted-foreground p-4 text-sm">
            {markdownError}
          </p>
        ) : null}
      </>
    );

  const reading = isReadingKind(kind);
  const url = preview.contents?.url ?? null;

  return (
    <MediaPreview
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={preview.filename}
      rememberAs={memoryKey}
      width={media ? mediaPreviewWidth(imageSize) : DOCUMENT_WIDTH}
      height={reading ? READING_HEIGHT : undefined}
    >
      {/* The corner controls are in place from the first paint, disabled
          until the complete file has arrived. */}
      {onReload !== undefined && (
        <ReloadCorner
          disabled={preview.contents === null}
          reloading={reloading}
          onReload={() => {
            setAsked(preview.contents);
            onReload();
          }}
        />
      )}
      {listed.length > 0 && (
        <PreviewCorner
          hint={showContents ? "Hide contents" : "Show contents"}
          offset="right-34"
          onClick={() => setContentsWanted(!showContents)}
          aria-pressed={showContents}
          data-leika-preview-contents
        >
          <TableOfContentsIcon />
        </PreviewCorner>
      )}
      <PreviewCorner
        hint="Download"
        offset="right-18"
        aria-label={`Download ${preview.filename}`}
        disabled={url === null}
        nativeButton={url === null}
        role={url === null ? undefined : "link"}
        render={
          url === null ? undefined : (
            <a href={url} download={preview.filename} />
          )
        }
      >
        <DownloadIcon />
      </PreviewCorner>
      {media ? (
        body
      ) : (
        <div
          ref={setReadingFrame}
          data-slot="file-preview-reading-frame"
          onClickCapture={(event) => {
            if (
              event.target instanceof Element &&
              event.target.closest('a[href^="#"]')
            )
              finishMounting();
          }}
          className={cn(
            // `min-h-0` lets the frame scroll; `overscroll-contain` keeps the
            // end of the document from scrolling whatever is behind it.
            "isolate min-h-0 overflow-auto overscroll-contain bg-popover [scrollbar-gutter:stable_both-edges]",
            fullscreen || reading ? "h-full" : FITTED_FRAME_HEIGHT,
          )}
        >
          {body}
        </div>
      )}
    </MediaPreview>
  );
}
