import type * as React from "react";
import { IMAGE_FIT_OBJECT_FIT } from "../ClientSettings";
import { MediaImage } from "../components/MediaImage";
import { useObjectUrl } from "../components/useObjectUrl";
import { useViewer } from "../ViewerContext";
import type {
  ViewportImagePane,
  ViewportMatplotlibPane,
} from "./ViewportState";

/** A picture filling its pane. An update changes the source of one
 * persistent `img`, which keeps showing the previous frame until the next
 * has loaded. */
function PaneImage({
  data,
  type,
  title,
  fit,
}: {
  data: BlobPart;
  type: string;
  title: string;
  fit: React.CSSProperties["objectFit"];
}) {
  const url = useObjectUrl(data, type);
  if (url === null) return null;
  return (
    <MediaImage
      src={url}
      alt={title}
      draggable={false}
      className="block size-full bg-(--leika-media-background) select-none"
      style={{ objectFit: fit }}
    />
  );
}

export function ViewportImageRenderer({ pane }: { pane: ViewportImagePane }) {
  const viewer = useViewer();
  // A fit the app named wins; otherwise the viewer's setting applies.
  const preferredFit = viewer.useSettings((state) => state.imageFit);
  return (
    <PaneImage
      data={pane.props._data}
      type={`image/${pane.props._format}`}
      title={pane.props.title}
      fit={IMAGE_FIT_OBJECT_FIT[pane.props.fit ?? preferredFit]}
    />
  );
}

/** A matplotlib figure, relayed as SVG. An `img` cannot run script the SVG
 * may carry, and scales the vector without a redraw in Python. */
export function ViewportMatplotlibRenderer({
  pane,
}: {
  pane: ViewportMatplotlibPane;
}) {
  return (
    <PaneImage
      data={pane.props._svg}
      type="image/svg+xml"
      title={pane.props.title}
      fit="contain"
    />
  );
}
