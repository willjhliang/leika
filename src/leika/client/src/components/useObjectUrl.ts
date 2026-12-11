import * as React from "react";

/** An object URL for `data` from the first render on, revoked once `data` is
 * replaced or the owner unmounts. A streamed `<img>` keeps its last frame
 * until the next one loads, since revoking a loaded URL leaves its pixels. */
export function useObjectUrl(data: BlobPart, type: string): string {
  const url = React.useMemo(
    () => URL.createObjectURL(new Blob([data], { type })),
    [data, type],
  );
  React.useEffect(() => () => URL.revokeObjectURL(url), [url]);
  return url;
}
