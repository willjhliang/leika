import * as React from "react";

/** An object URL for `data`, revoked when `data` is replaced or the owner
 * unmounts. It never passes through `null` between two sources, so a streamed
 * `<img>` keeps its last frame until the next one loads (revoking a loaded
 * URL leaves its pixels on screen). */
export function useObjectUrl(
  data: BlobPart | null,
  type: string,
): string | null {
  const [url, setUrl] = React.useState<string | null>(null);
  React.useEffect(() => {
    if (data === null) {
      setUrl(null);
      return;
    }
    const next = URL.createObjectURL(new Blob([data], { type }));
    setUrl(next);
    return () => URL.revokeObjectURL(next);
  }, [data, type]);
  return url;
}
