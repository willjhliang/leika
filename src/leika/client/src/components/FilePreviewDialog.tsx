import {
  DownloadIcon,
  FileIcon,
  RefreshCwIcon,
  TableOfContentsIcon,
} from "lucide-react";
import * as React from "react";

import { Spinner } from "@/components/ui/spinner";
import { cn } from "@/lib/utils";
import { formatBytes } from "../connectionStats";
import { useThrottledMessageSender } from "../WebsocketUtils";
import {
  beginFilePreviewScroll,
  closeFilePreview,
  filePreviewStore,
  FILE_PREVIEW_LEAD_CHARS,
  FILE_TEXT_PREVIEW_MAX_BYTES,
  finishFilePreviewScroll,
  PreviewImageSourcesContext,
  previewKindFor,
  previewMemoryKey,
  reloadIsOnItsWay,
  type FileContents,
  type FilePreview,
  type PreviewKind,
} from "../filePreview";
import { contentsOf, MARKDOWN_RENDER_MAX_SOURCE_BYTES } from "../markdown";
import {
  recallMarkdown,
  rememberMarkdown,
  type RenderedDocument,
} from "./markdownDocument";
import { MarkdownRenderer } from "./MarkdownRenderer";
import { MediaImage } from "./MediaImage";
import { MediaPreview, PreviewCorner } from "./MediaPreview";
import {
  mediaPreviewWidth,
  previewMediaClassName,
  type MediaSize,
} from "./mediaPreviewSize";
import { usePreviewContents, usePreviewFullscreen } from "./previewFlags";
import { usePreviewMarkdown } from "./usePreviewMarkdown";

const MIB = 1024 * 1024;
/** How long a pressed reload spins before giving up on an answer. */
const RELOAD_GIVE_UP_MS = 10_000;
/** How often an open preview asks whether its file changed. Asking from the
 * browser means a closed or crashed tab simply stops. */
const WATCH_INTERVAL_MS = 1000;
/** Writing takes the window's height, the frame filling what the title
 * leaves; a PDF or card gets a shorter fixed frame, and media none. */
const READING_HEIGHT = "calc(100dvh - 2rem)";
const DOCUMENT_WIDTH = "min(72rem, calc(100vw - 2rem))";

/** A textual Blob's text, read once `enabled`. The caller enables it only
 * after the popup has painted: a transition alone does not keep synchronous
 * Markdown work from running before the spinner is drawn. */
function useBlobText(
  blob: Blob | null,
  enabled: boolean,
  continuityKey: string,
): string | null {
  // Looked up only when the Blob changes: a render React bails out of keeps
  // its effect dependencies but skips the effects, so a cache filled
  // mid-life would make the next real render's dependencies look unchanged.
  const cached = React.useMemo(
    () => (blob === null ? null : (recallMarkdown(blob)?.source ?? null)),
    [blob],
  );
  const [read, setRead] = React.useState<{
    continuityKey: string;
    text: string;
  } | null>(null);
  const readable =
    enabled && blob !== null && blob.size <= FILE_TEXT_PREVIEW_MAX_BYTES;
  React.useEffect(() => {
    if (cached !== null) {
      // The continuity fallback while a later Blob decodes.
      setRead({ continuityKey, text: cached });
      return;
    }
    if (blob === null || !readable) {
      setRead(null);
      return;
    }
    // A new Blob of the same document keeps the old text until it decodes,
    // preserving the frame's scroll range; another file or viewer cannot.
    setRead((current) =>
      current?.continuityKey === continuityKey ? current : null,
    );
    let cancelled = false;
    void blob.text().then((text) => {
      if (cancelled) return;
      rememberMarkdown(blob, text);
      React.startTransition(() => setRead({ continuityKey, text }));
    });
    return () => {
      cancelled = true;
    };
  }, [blob, cached, continuityKey, readable]);
  if (cached !== null) return cached;
  return readable && read?.continuityKey === continuityKey ? read.text : null;
}

/** For file types without an in-browser viewer. */
function UnsupportedPreview({ filename, mimeType, sizeBytes }: FilePreview) {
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
        Leika cannot preview this kind of file. Download it to open it in
        another app.
      </p>
    </div>
  );
}

/** Reload, spinning while the answer is on its way (a reload of an unchanged
 * file otherwise looks like nothing happening) and finishing its turn. The
 * spin lasts until the contents it was pressed on are replaced. */
function ReloadCorner({
  contents,
  onReload,
}: {
  contents: FileContents | null;
  onReload: () => void;
}) {
  const [asked, setAsked] = React.useState<FileContents | null>(null);
  const [turning, setTurning] = React.useState(false);
  const reloading = asked !== null && asked === contents;
  React.useEffect(() => {
    if (!reloading) return;
    // A button removed while its preview is open never answers.
    const timer = window.setTimeout(() => setAsked(null), RELOAD_GIVE_UP_MS);
    return () => window.clearTimeout(timer);
  }, [reloading]);
  return (
    <PreviewCorner
      hint="Reload"
      disabled={contents === null}
      onClick={() => {
        setAsked(contents);
        setTurning(true);
        onReload();
      }}
      data-leika-preview-reload
    >
      <RefreshCwIcon
        className={cn(turning && "animate-spin")}
        onAnimationIteration={() => setTurning(reloading)}
      />
    </PreviewCorner>
  );
}

/** The wait for the file, or for a document read out of it. */
function PendingBody() {
  return (
    <div className="flex h-full min-h-40 items-center justify-center">
      <Spinner className="text-muted-foreground size-6" />
    </div>
  );
}

/** Writing in a 65ch measure at 15px: a preview has no inputs to line up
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

/** The file, in the viewer its kind calls for. */
function PreviewBody({
  kind,
  preview,
  text,
  document,
  showContents,
  mediaSize,
  onMediaSize,
}: {
  kind: PreviewKind;
  preview: FilePreview;
  text: string | null;
  document: RenderedDocument | null;
  showContents: boolean;
  mediaSize: MediaSize | null;
  onMediaSize: (size: MediaSize) => void;
}) {
  const url = preview.contents?.url;
  const [fullscreen] = usePreviewFullscreen(previewMemoryKey(preview));
  const media = previewMediaClassName(fullscreen);
  switch (kind) {
    case "image":
      return (
        <MediaImage
          src={url}
          alt={preview.filename}
          width={mediaSize?.width}
          height={mediaSize?.height}
          className={media}
          onSize={onMediaSize}
        />
      );
    case "video":
      return (
        <video
          src={url}
          controls
          className={media}
          onLoadedMetadata={({ currentTarget: { videoWidth, videoHeight } }) =>
            onMediaSize({ width: videoWidth, height: videoHeight })
          }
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
          aria-label={preview.filename}
          className="size-full rounded-lg"
        >
          <UnsupportedPreview {...preview} />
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
          <pre className="mx-auto max-w-[var(--measure)] font-mono text-[0.85em] leading-[1.5] whitespace-pre-wrap [overflow-wrap:anywhere]">
            {text}
          </pre>
        </ReadingColumn>
      );
    case "text":
      if (text === null) return <PendingBody />;
      // Data and source keep their lines, scrolling sideways.
      return (
        <pre className="bg-muted/40 min-h-full w-full overflow-x-auto rounded-lg p-4 font-mono text-xs whitespace-pre">
          {text}
        </pre>
      );
    case "unsupported":
      return <UnsupportedPreview {...preview} />;
  }
}

/** Mount point for previews, one per app: turns the dialog's watching and
 * reloading into server messages. */
export function FilePreviewHost() {
  const { subscribe, snapshot, watchedVersion } = filePreviewStore;
  const preview = React.useSyncExternalStore(subscribe, snapshot, snapshot);
  const version = React.useSyncExternalStore(
    subscribe,
    watchedVersion,
    watchedVersion,
  );
  const { send } = useThrottledMessageSender();
  const sourceUuid = preview?.sourceUuid ?? null;

  React.useEffect(() => {
    // No version: bytes, or a function only a press may run again.
    if (sourceUuid === null || version === null) return;
    const timer = window.setInterval(() => {
      // Until a reload lands the version stays old, so asking would fetch
      // the same file twice.
      if (document.hidden || reloadIsOnItsWay(sourceUuid)) return;
      send({ type: "GuiPreviewWatchMessage", uuid: sourceUuid, version });
    }, WATCH_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [sourceUuid, version, send]);

  if (preview === null) return null;
  return (
    <FilePreviewDialog
      // Remount stateful viewers for each preview.
      key={preview.id}
      preview={preview}
      onClose={() => closeFilePreview(preview.id)}
      onReload={
        sourceUuid === null
          ? undefined
          : () =>
              // Uncoalesced: two presses are two asks.
              send(
                { type: "GuiPreviewReloadMessage", uuid: sourceUuid },
                { coalesce: false },
              )
      }
    />
  );
}

/** A file in the popup its kind calls for: media at its own size, anything
 * else in a scrolling frame. The kind is known from the first message, so the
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
  const media = kind === "image" || kind === "video" || kind === "audio";
  const reading = kind === "markdown" || kind === "prose";
  const textual = reading || kind === "text";
  const [mediaSize, setMediaSize] = React.useState<MediaSize | null>(null);
  const [fullscreen] = usePreviewFullscreen(memoryKey);
  const [frame, setFrame] = React.useState<HTMLDivElement | null>(null);

  React.useEffect(() => {
    // `scrollend` does not bubble, so listen on the frame. One `scroll`
    // listener per gesture keeps scroll frames out of JavaScript.
    if (frame === null || !Reflect.has(frame, "onscrollend")) return;
    const id = preview.id;
    // The reader's place is where their last scroll stopped. Contents too
    // short to reach it, such as a file caught empty while it is rewritten in
    // place, clamp the frame to their end; until the reader scrolls, contents
    // that grow again return it to the place. Only a clamp is undone, so a
    // jump within a document and the browser's scroll anchoring stand.
    let place = frame.scrollTop;
    let clamped = false;
    let scrolling = false;
    const start = () => {
      scrolling = true;
      beginFilePreviewScroll(id);
    };
    const listen = () =>
      frame.addEventListener("scroll", start, { once: true, passive: true });
    const finish = () => {
      scrolling = false;
      const end = frame.scrollHeight - frame.clientHeight;
      clamped = frame.scrollTop < place && frame.scrollTop >= end - 1;
      if (!clamped) place = frame.scrollTop;
      finishFilePreviewScroll(id);
      listen();
    };
    const resized = new ResizeObserver(() => {
      if (clamped && !scrolling) frame.scrollTop = place;
    });
    const observeContents = () => {
      resized.disconnect();
      for (const child of frame.children) resized.observe(child);
    };
    const replaced = new MutationObserver(observeContents);
    replaced.observe(frame, { childList: true });
    observeContents();
    listen();
    frame.addEventListener("scrollend", finish);
    return () => {
      frame.removeEventListener("scroll", start);
      frame.removeEventListener("scrollend", finish);
      resized.disconnect();
      replaced.disconnect();
    };
  }, [preview.id, frame]);

  // The text is read here rather than in the body, since the contents corner
  // depends on what the document holds.
  const textKey = `${memoryKey}\0${preview.filename}\0${kind}`;
  const [paintedKey, setPaintedKey] = React.useState<string | null>(null);
  React.useEffect(() => {
    if (!textual || frame === null) return;
    // From the mounted portal (Base UI may mount it a commit later), two
    // frames give the browser a paint of the spinner before text work.
    let request = requestAnimationFrame(() => {
      request = requestAnimationFrame(() => setPaintedKey(textKey));
    });
    return () => cancelAnimationFrame(request);
  }, [frame, textual, textKey]);
  const blob = preview.contents?.blob ?? null;
  const completeText = useBlobText(
    blob,
    textual &&
      paintedKey === textKey &&
      (kind !== "markdown" ||
        (blob !== null && blob.size <= MARKDOWN_RENDER_MAX_SOURCE_BYTES)),
    textKey,
  );
  const lead =
    preview.textLead ?? completeText?.slice(0, FILE_PREVIEW_LEAD_CHARS) ?? null;
  const stream = preview.textStream;
  const streamed =
    preview.transferId === null ||
    stream?.sourceVersion === preview.sourceVersion
      ? stream
      : undefined;
  const text = completeText ?? streamed?.text ?? lead;
  const markdown = kind === "markdown";
  const { document, failed, finishMounting } = usePreviewMarkdown(
    markdown ? text : null,
    markdown ? lead : null,
    textKey,
    completeText !== null || stream?.complete === true,
    completeText !== null,
  );
  const headings = document?.headings;
  const listed = React.useMemo(
    () => (headings === undefined ? [] : contentsOf(headings)),
    [headings],
  );
  const [contentsWanted, setContentsWanted] = usePreviewContents(memoryKey);
  // The remembered wish survives an edit that removes the headings.
  const showContents = contentsWanted && listed.length > 0;

  const imageSources = streamed?.imageSources;
  const pending = completeText === null;
  const imageContext = React.useMemo(
    () => ({ sources: imageSources, pending }),
    [imageSources, pending],
  );
  const limit =
    markdown && preview.sizeBytes > MARKDOWN_RENDER_MAX_SOURCE_BYTES
      ? `${MARKDOWN_RENDER_MAX_SOURCE_BYTES / MIB} MiB, the most Leika renders as Markdown`
      : textual && preview.sizeBytes > FILE_TEXT_PREVIEW_MAX_BYTES
        ? `${FILE_TEXT_PREVIEW_MAX_BYTES / MIB} MiB, the most Leika previews as text`
        : null;
  const notice =
    limit !== null
      ? `${preview.filename} is larger than ${limit}. Download it to read the whole file.`
      : failed
        ? "Leika could not render this Markdown. Download the file to read the rest."
        : null;

  const body =
    preview.contents === null && (!textual || text === null) ? (
      <PendingBody />
    ) : (
      <>
        <PreviewImageSourcesContext value={imageContext}>
          <PreviewBody
            kind={kind}
            preview={preview}
            text={text}
            document={document}
            showContents={showContents}
            mediaSize={mediaSize}
            onMediaSize={setMediaSize}
          />
        </PreviewImageSourcesContext>
        {notice !== null && (
          <div
            role="status"
            className="flex h-full min-h-40 items-center justify-center px-6 text-center"
          >
            <p className="text-muted-foreground max-w-sm text-sm">{notice}</p>
          </div>
        )}
      </>
    );
  const url = preview.contents?.url ?? null;

  return (
    <MediaPreview
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={preview.filename}
      rememberAs={memoryKey}
      width={media ? mediaPreviewWidth(mediaSize) : DOCUMENT_WIDTH}
      height={reading ? READING_HEIGHT : undefined}
      // In place from the first paint, disabled until the complete file has
      // arrived.
      corners={
        <>
          {listed.length > 0 && (
            <PreviewCorner
              hint={
                showContents
                  ? "Hide table of contents"
                  : "Show table of contents"
              }
              aria-label="Table of contents"
              aria-pressed={showContents}
              // Only where the list can appear (MarkdownRenderer).
              className="hidden @contents-rail/preview:inline-flex"
              onClick={() => setContentsWanted(!showContents)}
            >
              <TableOfContentsIcon />
            </PreviewCorner>
          )}
          {onReload !== undefined && (
            <ReloadCorner contents={preview.contents} onReload={onReload} />
          )}
          <PreviewCorner
            hint="Download"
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
        </>
      }
    >
      {media ? (
        body
      ) : (
        <div
          ref={setFrame}
          data-slot="file-preview-reading-frame"
          onClickCapture={(event) => {
            const target = event.target;
            if (target instanceof Element && target.closest('a[href^="#"]'))
              finishMounting();
          }}
          className={cn(
            // `min-h-0` lets the frame scroll; `overscroll-contain` keeps the
            // end of the document from scrolling whatever is behind it.
            "isolate min-h-0 overflow-auto overscroll-contain bg-popover [scrollbar-gutter:stable_both-edges]",
            fullscreen || reading ? "h-full" : "h-[70dvh]",
          )}
        >
          {body}
        </div>
      )}
    </MediaPreview>
  );
}
