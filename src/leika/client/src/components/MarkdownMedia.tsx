// Images inside a Markdown document. A drawn document is cached by source, so
// it cannot capture a callback: a controller around it supplies one through
// context and owns the document's one image viewer.

import * as React from "react";

import { cn } from "@/lib/utils";
import {
  PreviewImageSourcesContext,
  previewImageSourceKey,
} from "../filePreview";
import { serverUrl } from "../SearchParamsUtils";
import { useViewer } from "../ViewerContext";
import { MediaImage } from "./MediaImage";
import { MediaPreview, MediaSurface } from "./MediaPreview";
import {
  mediaPreviewWidth,
  previewMediaClassName,
  type MediaSize,
} from "./mediaPreviewSize";
import { usePreviewFullscreen } from "./previewFlags";

type AnchorProps = React.AnchorHTMLAttributes<HTMLAnchorElement>;

interface MarkdownImageProps extends React.ImgHTMLAttributes<HTMLImageElement> {
  /** Set by MarkdownLink, so the expand button is the anchor's sibling
   * rather than interactive content inside it. */
  linkedBy?: AnchorProps;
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

const OpenImageContext = React.createContext<
  ((image: SelectedImage) => void) | null
>(null);
const InsideLinkContext = React.createContext(false);

/** Give one drawn document one image viewer. */
export function MarkdownMediaController({
  children,
}: {
  children: React.ReactNode;
}) {
  // The selection outlives `open` until the dialog's teardown finishes, so
  // its title and media do not vanish separately.
  const [selected, setSelected] = React.useState<SelectedImage | null>(null);
  const [open, setOpen] = React.useState(false);
  const openImage = React.useCallback((image: SelectedImage) => {
    setSelected(image);
    setOpen(true);
  }, []);
  return (
    <OpenImageContext value={openImage}>
      {children}
      {selected !== null && (
        <SelectedImagePreview
          image={selected}
          open={open}
          onOpenChange={setOpen}
        />
      )}
    </OpenImageContext>
  );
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

/** Whether an image is drawn, and its measured size: only Leika's assets and
 * inline `data:image/` URLs are drawn, so opening a document makes no request
 * the reader did not ask for. An asset's size rides in its URL query, since an
 * HTML tag on a line of its own would open an HTML block. */
function drawable(src: string | undefined): { size: MediaSize | null } | null {
  if (src?.startsWith("data:image/")) return { size: null };
  if (!src?.startsWith("/leika-assets/")) return null;
  const measured = /[?&]w=(\d+)&h=(\d+)/.exec(src);
  return {
    size: measured && {
      width: Number(measured[1]),
      height: Number(measured[2]),
    },
  };
}

/** A compact key for an image's remembered full-window flag, since a data URL
 * can be megabytes. */
function imageMemoryKey(src: string): string {
  let hash = 0x811c9dc5;
  for (let index = 0; index < src.length; index += 1) {
    hash = Math.imul(hash ^ src.charCodeAt(index), 0x01000193);
  }
  return `markdown-image:${src.length.toString(36)}:${(hash >>> 0).toString(36)}`;
}

/** Content inside its link, which a server's root-relative URL leads from
 * the root of `server`. A link out of the document opens in a new tab, since
 * leaving would end the live session; one within it scrolls there
 * (MarkdownRenderer). */
function linked(
  content: React.ReactNode,
  link: AnchorProps | undefined,
  server: string,
) {
  if (link === undefined) return content;
  return (
    <a
      {...link}
      href={link.href && serverUrl(server, link.href)}
      target={link.href?.startsWith("#") ? undefined : "_blank"}
      rel="noreferrer noopener"
    >
      {content}
    </a>
  );
}

/** An image made by Markdown, expandable when a controller owns it. */
export function MarkdownImage({ linkedBy, ...props }: MarkdownImageProps) {
  const { server } = useViewer();
  const openImage = React.use(OpenImageContext);
  const insideLink = React.use(InsideLinkContext);
  const streamed = React.use(PreviewImageSourcesContext);
  const imageRef = React.useRef<HTMLImageElement | null>(null);

  // A streamed preview names figures relative to the document until the
  // server has registered each one.
  let resolved: string | undefined;
  try {
    resolved = streamed?.sources?.get(previewImageSourceKey(props.src ?? ""));
  } catch {
    // An unparseable reference resolves to nothing, like an unknown one.
  }
  if (streamed?.pending && resolved === undefined) {
    if (!props.alt) return null;
    const alt = (
      <span className="block text-center text-sm text-muted-foreground">
        {props.alt}
      </span>
    );
    return linked(alt, linkedBy, server);
  }
  const src = resolved ?? props.src;
  const allowed = drawable(src);
  if (src === undefined || allowed === null) {
    // Never fetched: the image is a link the reader can choose to follow.
    const link =
      linkedBy ?? (src === undefined || insideLink ? undefined : { href: src });
    return linked(props.alt?.trim() || src, link, server);
  }

  // A measured asset's box is reserved, so its fetch can wait until the
  // reader nears it without moving the document.
  const deferred = allowed.size !== null;
  const url = serverUrl(server, src);
  const image = (
    <MediaImage
      ref={imageRef}
      {...props}
      src={url}
      width={allowed.size?.width ?? props.width}
      height={allowed.size?.height ?? props.height}
      className={cn(
        "text-center text-sm text-muted-foreground",
        props.className,
      )}
      loading={deferred ? "lazy" : props.loading}
      decoding={deferred ? "async" : props.decoding}
    />
  );
  // A link with other children cannot lift the image out, so it stays an
  // ordinary link with no nested control.
  if (openImage === null || insideLink) return linked(image, linkedBy, server);

  const title = props.alt?.trim() || "Image";
  const expand = () => {
    const element = imageRef.current;
    openImage({
      alt: props.alt ?? "",
      key: imageMemoryKey(src),
      size:
        element !== null && element.naturalWidth > 0
          ? { width: element.naturalWidth, height: element.naturalHeight }
          : allowed.size,
      src: url,
      title,
      titleAttribute: props.title,
    });
  };
  return (
    <MediaSurface
      subject="image"
      accessibleLabel={`Expand image: ${title}`}
      inline
      onExpand={expand}
    >
      {linked(image, linkedBy, server)}
    </MediaSurface>
  );
}

/** A link that hoists a sole image's expand button beside the anchor. */
export function MarkdownLink({ children, ...props }: AnchorProps) {
  const { server } = useViewer();
  const child = React.Children.toArray(children)[0];
  if (
    React.Children.count(children) === 1 &&
    React.isValidElement<MarkdownImageProps>(child) &&
    child.type === MarkdownImage
  ) {
    return React.cloneElement(child, { linkedBy: { ...props, children } });
  }
  return (
    <InsideLinkContext value={true}>
      {linked(children, props, server)}
    </InsideLinkContext>
  );
}

/** Draw only a picture's fallback image: `source[srcset]` starts fetching
 * before anything can vet its address. */
export function MarkdownPicture({ children }: { children?: React.ReactNode }) {
  return React.Children.toArray(children).filter(
    (child) => React.isValidElement(child) && child.type === MarkdownImage,
  );
}
