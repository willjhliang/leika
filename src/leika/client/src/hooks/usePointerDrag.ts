import * as React from "react";

/** True from pointerdown until the pointer is released or cancelled anywhere
 * on the page — a drag's release usually lands outside the control. */
export function usePointerDrag(): [dragging: boolean, start: () => void] {
  const [dragging, setDragging] = React.useState(false);
  React.useEffect(() => {
    if (!dragging) return;
    const listening = new AbortController();
    for (const type of ["pointerup", "pointercancel"])
      window.addEventListener(type, () => setDragging(false), {
        signal: listening.signal,
      });
    return () => listening.abort();
  }, [dragging]);
  const start = React.useCallback(() => setDragging(true), []);
  return [dragging, start];
}
