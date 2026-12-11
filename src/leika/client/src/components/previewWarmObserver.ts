type PreviewWarmObserver = Pick<IntersectionObserver, "disconnect" | "observe">;
type PreviewWarmObserverFactory = (
  callback: (
    entries: readonly Pick<IntersectionObserverEntry, "isIntersecting">[],
  ) => void,
) => PreviewWarmObserver;

/** Ask once for an enabled preview button's file when it scrolls into view.
 * Returns the cleanup. */
export function startPreviewWarmObservation(
  enabled: boolean,
  node: Element | null,
  uuid: string,
  send: (message: { type: "GuiPreviewWarmMessage"; uuid: string }) => void,
  createObserver: PreviewWarmObserverFactory = (callback) =>
    new IntersectionObserver((entries) => callback(entries)),
): () => void {
  if (!enabled || node === null) return () => {};
  let sent = false;
  const observer = createObserver((entries) => {
    if (sent || !entries.some((entry) => entry.isIntersecting)) return;
    sent = true;
    observer.disconnect();
    send({ type: "GuiPreviewWarmMessage", uuid });
  });
  observer.observe(node);
  return () => observer.disconnect();
}
