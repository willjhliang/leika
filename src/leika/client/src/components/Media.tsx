import * as React from "react";

import { Field, FieldLabel } from "@/components/ui/field";
import type { GuiImageMessage, GuiPlotlyMessage } from "../WebsocketMessages";
import { PlotlyPlot } from "../viewport/PlotlyPlot";
import { guiLabelClassName } from "./guiLabelStyles";
import { HoverScrollText } from "./HoverScrollText";
import { MediaImage } from "./MediaImage";
import { MediaPreview, MediaSurface } from "./MediaPreview";
import { mediaPreviewWidth, previewMediaClassName } from "./mediaPreviewSize";
import { usePreviewFullscreen } from "./previewFlags";
import { useObjectUrl } from "./useObjectUrl";

/** The panel's copy of an image, memoized: opening the preview does not
 * render it again. */
const InlineImage = React.memo(function InlineImage({
  src,
  label,
  width,
  height,
  onExpand,
}: {
  src: string;
  label: string | null;
  width: number;
  height: number;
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
        {/* Spans the panel, upscaling a narrow image; its size holds the
            image's shape while it decodes. */}
        <MediaImage
          src={src}
          alt={label ?? ""}
          width={width}
          height={height}
          className="block h-auto w-full rounded-lg"
        />
      </MediaSurface>
    </Field>
  );
});

/** An image that expands into a preview at its natural size. */
export function ImageComponent({ uuid, props }: GuiImageMessage) {
  const src = useObjectUrl(props._data, `image/${props._format}`);
  const { _width: width, _height: height } = props;
  const [opened, setOpened] = React.useState(false);
  const expand = React.useCallback(() => setOpened(true), []);
  const [fullscreen] = usePreviewFullscreen(uuid);
  return (
    <>
      <InlineImage
        src={src}
        label={props.label}
        width={width}
        height={height}
        onExpand={expand}
      />
      <MediaPreview
        open={opened}
        onOpenChange={setOpened}
        title={props.label ?? "Image"}
        rememberAs={uuid}
        width={mediaPreviewWidth({ width, height })}
      >
        <MediaImage
          src={src}
          alt={props.label ?? ""}
          width={width}
          height={height}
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
