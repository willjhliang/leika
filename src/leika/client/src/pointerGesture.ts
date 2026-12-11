/** Follow one pointer on `window` until it lifts or is cancelled, by the
 * browser or by Escape; other pointers are ignored. Returns a detach function
 * that is safe to call twice. */
export function bindPointerGesture(
  onMove: (event: PointerEvent) => void,
  onEnd: (event: PointerEvent, cancelled: boolean) => void,
  pointerId: number,
): () => void {
  const handleMove = (event: PointerEvent) => {
    if (event.pointerId === pointerId) onMove(event);
  };
  const handleEnd = (event: PointerEvent) => {
    if (event.pointerId !== pointerId) return;
    onEnd(event, event.type === "pointercancel");
  };
  // Captured, so a drag takes Escape before window-level shortcuts see it.
  const handleKey = (event: KeyboardEvent) => {
    if (event.key !== "Escape") return;
    event.preventDefault();
    onEnd(new PointerEvent("pointercancel", { pointerId }), true);
  };
  window.addEventListener("pointermove", handleMove);
  window.addEventListener("pointerup", handleEnd);
  window.addEventListener("pointercancel", handleEnd);
  window.addEventListener("keydown", handleKey, { capture: true });
  let attached = true;
  return () => {
    if (!attached) return;
    attached = false;
    window.removeEventListener("pointermove", handleMove);
    window.removeEventListener("pointerup", handleEnd);
    window.removeEventListener("pointercancel", handleEnd);
    window.removeEventListener("keydown", handleKey, { capture: true });
  };
}

/** Capture a pointer if it is still active. */
export function tryCapture(element: Element, pointerId: number): void {
  try {
    element.setPointerCapture(pointerId);
  } catch {
    // The pointer may already have been released.
  }
}

/** Release a pointer if this element still owns it. */
export function tryRelease(element: Element, pointerId: number): void {
  try {
    element.releasePointerCapture(pointerId);
  } catch {
    // Capture may already have been released by the browser.
  }
}
