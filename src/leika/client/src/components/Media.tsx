import * as React from "react";

import { Field, FieldLabel } from "@/components/ui/field";
import type { GuiImageMessage, GuiPlotlyMessage } from "../WebsocketMessages";
import { PlotlyPlot } from "../viewport/PlotlyPlot";
import { guiLabelClassName } from "./guiLabelStyles";
import { HoverScrollText } from "./HoverScrollText";
import { MediaImage } from "./MediaImage";
import { MediaPreview, MediaSurface } from "./MediaPreview";
import {
  mediaPreviewWidth,
  previewMediaClassName,
  type MediaSize,
} from "./mediaPreviewSize";
import { usePreviewFullscreen } from "./previewFlags";
import { useObjectUrl } from "./useObjectUrl";

/** The panel's copy of an image, memoized: opening the preview or learning
 * the image's size does not render it again. */
const InlineImage = React.memo(function InlineImage({
  src,
  label,
  onSize,
  onExpand,
}: {
  src: string;
  label: string | null;
  onSize: (size: MediaSize) => void;
  onExpand: () => void;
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
          src={src}
          alt={label ?? ""}
          className="block h-auto w-full rounded-lg"
          onSize={onSize}
        />
      </MediaSurface>
    </Field>
  );
});

/** An image that expands into a preview at its natural size. */
export function ImageComponent({ uuid, props }: GuiImageMessage) {
  const src = useObjectUrl(props._data, `image/${props._format}`);
  const [size, setSize] = React.useState<MediaSize | null>(null);
  const [opened, setOpened] = React.useState(false);
  const expand = React.useCallback(() => setOpened(true), []);
  const [fullscreen] = usePreviewFullscreen(uuid);
  return (
    <>
      <InlineImage
        src={src}
        label={props.label}
        onSize={setSize}
        onExpand={expand}
      />
      <MediaPreview
        open={opened}
        onOpenChange={setOpened}
        title={props.label ?? "Image"}
        rememberAs={uuid}
        width={mediaPreviewWidth(size)}
      >
        <MediaImage
          src={src}
          alt={props.label ?? ""}
          className={previewMediaClassName(fullscreen)}
        />
      </MediaPreview>
    </>
  );
}

/** A Plotly figure that expands into a preview, titled by its kind since a
 * plot has no label. */
export function PlotlyComponent({
  uuid,
  props: {
    _plotly_json_str: figureJson,
    _theme_templates: themeTemplates,
    aspect,
  },
}: GuiPlotlyMessage) {
  const [opened, setOpened] = React.useState(false);
  const plot = (
    <PlotlyPlot
      figureJson={figureJson}
      themeTemplates={themeTemplates}
      aspect={aspect}
      className="overflow-hidden"
    />
  );
  return (
    <>
      <MediaSurface subject="plot" onExpand={() => setOpened(true)}>
        {plot}
      </MediaSurface>
      <MediaPreview
        open={opened}
        onOpenChange={setOpened}
        title="Plot"
        rememberAs={uuid}
      >
        {plot}
      </MediaPreview>
    </>
  );
}
