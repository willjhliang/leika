// Images inside a Markdown document. The parsed document is cached by source,
// so it cannot capture a callback; a controller around it supplies one through
// context and owns the document's single image preview.

import * as React from "react";
import {
  PreviewImageSourcesContext,
  previewImageSourceKey,
} from "../previewImageSources";

import { cn } from "@/lib/utils";

import { MediaImage } from "./MediaImage";
import { InlineMediaSurface, MediaPreview } from "./MediaPreview";
import {
  mediaPreviewWidth,
  previewMediaClassName,
  type MediaSize,
} from "./mediaPreviewSize";
import { usePreviewFullscreen } from "./previewFlags";

interface MarkdownImageProps extends React.ImgHTMLAttributes<HTMLImageElement> {
  /** Set by MarkdownLink, so the expand button is the anchor's sibling
   * rather than interactive content inside it. */
  linkedBy?: React.AnchorHTMLAttributes<HTMLAnchorElement>;
  src?: string;
}

interface SelectedImage {
  alt: string;
  key: string;
  size: MediaSize | null;
  src: string;
  title: string;
  titleAttribute?: string;
}

const MarkdownMediaContext = React.createContext<{
  openImage: (image: SelectedImage) => void;
} | null>(null);
const InsideUnliftedLinkContext = React.createContext(false);

/** Whether a document's image is drawn: only Leika's assets and inline
 * `data:image/` URLs are, so opening a document never makes a request the
 * reader did not ask for. An asset's measured size rides in its URL query,
 * because an HTML tag on a line of its own would open an HTML block. */
function drawableImage(
  src: string | undefined,
): { size: MediaSize | null } | null {
  if (src?.startsWith("/leika-assets/")) {
    const measured = /[?&]w=(\d+)&h=(\d+)/.exec(src);
    return {
      size:
        measured === null
          ? null
          : { width: Number(measured[1]), height: Number(measured[2]) },
    };
  }
  return src?.startsWith("data:image/") ? { size: null } : null;
}

function SelectedImagePreview({
  image,
  open,
  onOpenChange,
}: {
  image: SelectedImage;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const [fullscreen] = usePreviewFullscreen(image.key);
  return (
    <MediaPreview
      open={open}
      onOpenChange={onOpenChange}
      title={image.title}
      rememberAs={image.key}
      width={mediaPreviewWidth(image.size)}
    >
      <MediaImage
        src={image.src}
        alt={image.alt}
        title={image.titleAttribute}
        width={image.size?.width}
        height={image.size?.height}
        className={previewMediaClassName(fullscreen)}
      />
    </MediaPreview>
  );
}

/** Give one rendered document one shared image viewer. */
export function MarkdownMediaController({
  children,
}: {
  children: React.ReactNode;
}) {
  // The selection outlives `open` until the dialog's teardown finishes, so its
  // title and media do not vanish separately.
  const [selected, setSelected] = React.useState<SelectedImage | null>(null);
  const [open, setOpen] = React.useState(false);
  const openImage = React.useCallback((image: SelectedImage) => {
    setSelected(image);
    setOpen(true);
  }, []);
  const context = React.useMemo(() => ({ openImage }), [openImage]);

  return (
    <MarkdownMediaContext value={context}>
      {children}
      {selected === null ? null : (
        <SelectedImagePreview
          image={selected}
          open={open}
          onOpenChange={setOpen}
        />
      )}
    </MarkdownMediaContext>
  );
}

/** A compact identity for the remembered full-window flag. A document may
 * use multi-megabyte data URLs, so two 32-bit hashes and the length stand in
 * for the source rather than retaining it. */
function imageMemoryKey(src: string): string {
  let first = 0x811c9dc5;
  let second = 0x9e3779b9;
  for (let index = 0; index < src.length; index += 1) {
    const code = src.charCodeAt(index);
    first = Math.imul(first ^ code, 0x01000193);
    second = Math.imul(second ^ code, 0x85ebca6b);
  }
  return `markdown-image:${src.length.toString(36)}:${(first >>> 0).toString(36)}:${(second >>> 0).toString(36)}`;
}

function anchorAround(
  image: React.ReactElement,
  linkedBy: React.AnchorHTMLAttributes<HTMLAnchorElement> | undefined,
): React.ReactElement {
  if (linkedBy === undefined) return image;
  return (
    <a {...linkedBy} rel="noreferrer noopener">
      {image}
    </a>
  );
}

/** An image made by Markdown, expandable when a controller owns it. */
export function MarkdownImage({
  linkedBy,
  ...sourceProps
}: MarkdownImageProps) {
  const controller = React.useContext(MarkdownMediaContext);
  const insideUnliftedLink = React.useContext(InsideUnliftedLinkContext);
  const preview = React.useContext(PreviewImageSourcesContext);
  const imageRef = React.useRef<HTMLImageElement | null>(null);

  // A streamed preview names figures relative to the document until the
  // server has registered each one.
  let resolved: string | undefined;
  try {
    resolved = preview?.sources?.get(
      previewImageSourceKey(sourceProps.src ?? ""),
    );
  } catch {
    // An unparseable reference resolves to nothing, like an unknown one.
  }
  if (preview?.pending && resolved === undefined) {
    return sourceProps.alt
      ? anchorAround(
          <span className="block text-center text-sm text-muted-foreground">
            {sourceProps.alt}
          </span>,
          linkedBy,
        )
      : null;
  }
  const src = resolved ?? sourceProps.src;
  const drawable = drawableImage(src);
  if (src === undefined || drawable === null) {
    // Never fetched: the image is a link the reader can choose to follow.
    const text = sourceProps.alt?.trim() || src;
    const link =
      linkedBy ??
      (src === undefined || insideUnliftedLink ? undefined : { href: src });
    return anchorAround(<>{text}</>, link);
  }

  // A measured asset's box is reserved, so its fetch can wait until the
  // reader nears it without moving the document.
  const deferred = drawable.size !== null;
  const image = (
    <MediaImage
      ref={imageRef}
      {...sourceProps}
      src={src}
      width={drawable.size?.width ?? sourceProps.width}
      height={drawable.size?.height ?? sourceProps.height}
      className={cn(
        "text-center text-sm text-muted-foreground",
        sourceProps.className,
      )}
      loading={deferred ? "lazy" : sourceProps.loading}
      decoding={deferred ? "async" : sourceProps.decoding}
    />
  );

  // A link with mixed children cannot lift the image out, so it stays an
  // ordinary link with no nested interactive control.
  if (controller === null || insideUnliftedLink) {
    return anchorAround(image, linkedBy);
  }

  const title = sourceProps.alt?.trim() || "Image";
  const expand = () => {
    const element = imageRef.current;
    controller.openImage({
      alt: sourceProps.alt ?? "",
      key: imageMemoryKey(src),
      size:
        element !== null && element.naturalWidth > 0
          ? { width: element.naturalWidth, height: element.naturalHeight }
          : drawable.size,
      src,
      title,
      titleAttribute: sourceProps.title,
    });
  };

  return (
    <InlineMediaSurface
      subject="image"
      accessibleLabel={`Expand image: ${title}`}
      onExpand={expand}
    >
      {anchorAround(image, linkedBy)}
    </InlineMediaSurface>
  );
}

/** A link that hoists a sole image's expand button beside the anchor. */
export function MarkdownLink({
  children,
  ...props
}: React.AnchorHTMLAttributes<HTMLAnchorElement>) {
  const child = React.Children.toArray(children)[0];
  if (
    React.Children.count(children) === 1 &&
    React.isValidElement<MarkdownImageProps>(child) &&
    child.type === MarkdownImage
  ) {
    return React.cloneElement(child, {
      linkedBy: { ...props, children },
    });
  }
  return (
    <InsideUnliftedLinkContext value={true}>
      <a {...props} rel="noreferrer noopener">
        {children}
      </a>
    </InsideUnliftedLinkContext>
  );
}

/** Draw only a picture's fallback image: `source[srcset]` starts fetching
 * before anything can vet its address. */
export function MarkdownPicture(
  props: React.HTMLAttributes<HTMLPictureElement>,
) {
  return (
    <>
      {React.Children.toArray(props.children).filter(
        (child) => React.isValidElement(child) && child.type === MarkdownImage,
      )}
    </>
  );
}
