import type * as React from "react";

import type { MediaSize } from "./mediaPreviewSize";

/** A plain `<img>` that can report its natural size once loaded, which a
 * media preview opens at. */
export function MediaImage({
  onSize,
  ...props
}: Omit<React.ComponentProps<"img">, "onLoad"> & {
  onSize?: (size: MediaSize) => void;
}) {
  return (
    <img
      {...props}
      onLoad={
        onSize &&
        ((event) =>
          onSize({
            width: event.currentTarget.naturalWidth,
            height: event.currentTarget.naturalHeight,
          }))
      }
    />
  );
}
