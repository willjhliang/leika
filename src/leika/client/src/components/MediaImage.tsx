import type * as React from "react";

import type { MediaSize } from "./mediaPreviewSize";

/** An `<img>` that reports its natural size once loaded, for a preview to
 * open at. */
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
