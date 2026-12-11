import React, { useState } from "react";

import { Field, FieldLabel } from "@/components/ui/field";
import { GuiImageMessage } from "../WebsocketMessages";
import { MediaImage } from "./MediaImage";
import { MediaPreview, MediaSurface } from "./MediaPreview";
import {
  mediaPreviewWidth,
  previewMediaClassName,
  type MediaSize,
} from "./mediaPreviewSize";
import { usePreviewFullscreen } from "./previewFlags";
import { guiLabelClassName } from "./guiLabelStyles";
import { HoverScrollText } from "./HoverScrollText";
import { useObjectUrl } from "./useObjectUrl";

const ImageWithExpand = React.memo(function ImageWithExpand({
  imageUrl,
  label,
  onSize,
  onExpand,
}: {
  imageUrl: string;
  label: string | null;
  onSize: (size: MediaSize) => void;
  onExpand?: () => void;
}) {
  return (
    <Field>
      {label === null ? null : (
        <FieldLabel className={guiLabelClassName}>
          <HoverScrollText className="w-full">{label}</HoverScrollText>
        </FieldLabel>
      )}
      <MediaSurface subject="image" onExpand={onExpand}>
        {/* Spans the panel, upscaling a narrow image. */}
        <MediaImage
          src={imageUrl}
          alt={label ?? ""}
          className="block h-auto w-full rounded-lg"
          onSize={onSize}
        />
      </MediaSurface>
    </Field>
  );
});

function ImageComponent({ uuid, props }: GuiImageMessage) {
  const imageUrl = useObjectUrl(props._data, `image/${props._format}`);
  const [imageSize, setImageSize] = useState<MediaSize | null>(null);
  const [opened, setOpened] = useState(false);
  // Stable, so the memo above skips re-rendering the inline copy.
  const expand = React.useCallback(() => setOpened(true), []);
  const [fullscreen] = usePreviewFullscreen(uuid);

  if (imageUrl === null) return null;

  return (
    <>
      <ImageWithExpand
        imageUrl={imageUrl}
        label={props.label}
        onSize={setImageSize}
        onExpand={expand}
      />
      <MediaPreview
        open={opened}
        onOpenChange={setOpened}
        title={props.label ?? "Image"}
        rememberAs={uuid}
        width={mediaPreviewWidth(imageSize)}
      >
        <MediaImage
          src={imageUrl}
          alt={props.label ?? ""}
          className={previewMediaClassName(fullscreen)}
        />
      </MediaPreview>
    </>
  );
}

export default ImageComponent;
