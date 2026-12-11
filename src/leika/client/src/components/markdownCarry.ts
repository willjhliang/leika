/** A fixed beat: quick enough for navigation, long enough to show direction. */
export const MARKDOWN_CARRY_DURATION_MS = 200;

/** Frames the carry keeps following late layout after it arrives. */
export const MARKDOWN_CARRY_SETTLEMENT_FRAMES = 12;

export interface MarkdownCarryPlatform {
  now: () => number;
  requestFrame: (callback: (now: number) => void) => number;
  cancelFrame: (handle: number) => void;
}

const browserPlatform: MarkdownCarryPlatform = {
  now: () => performance.now(),
  requestFrame: (callback) => requestAnimationFrame(callback),
  cancelFrame: (handle) => cancelAnimationFrame(handle),
};

const CANCEL_EVENTS = ["wheel", "touchstart", "pointerdown", "keydown"];

/** The one carry in flight; a new one replaces it. */
let active: { owner: object; cancel: () => void } | null = null;

/** Cancel the carry in flight, or only `owner`'s when one is given. */
export function cancelMarkdownCarry(owner?: object): void {
  if (owner === undefined || active?.owner === owner) active?.cancel();
}

/** Scroll `frame` until `target` is at its top, following the target's live
 * position as late layout moves it, then hold it there for a few frames. The
 * reader's own input cancels it. */
export function startMarkdownCarry(
  frame: HTMLElement,
  target: HTMLElement,
  owner: object,
  platform: MarkdownCarryPlatform = browserPlatform,
): void {
  cancelMarkdownCarry();
  const from = frame.scrollTop;
  const started = platform.now();
  let handle = 0;
  let settled = 0;
  const stop = (pendingFrame: boolean) => {
    // A listener or frame already dispatched owns only its own carry.
    if (active !== carry) return;
    active = null;
    if (pendingFrame) platform.cancelFrame(handle);
    for (const event of CANCEL_EVENTS) {
      frame.removeEventListener(event, carry.cancel);
    }
  };
  const carry = { owner, cancel: () => stop(true) };
  const step = (now: number) => {
    if (active !== carry) return;
    if (!frame.isConnected || !target.isConnected) return stop(false);
    const offset =
      target.getBoundingClientRect().top - frame.getBoundingClientRect().top;
    const end = frame.scrollHeight - frame.clientHeight;
    const to = Math.max(0, Math.min(frame.scrollTop + offset, end));
    const progress = Math.min(1, (now - started) / MARKDOWN_CARRY_DURATION_MS);
    frame.scrollTop = from + (to - from) * (1 - (1 - progress) ** 3);
    if (progress === 1) {
      if (settled === MARKDOWN_CARRY_SETTLEMENT_FRAMES) return stop(false);
      settled += 1;
    }
    handle = platform.requestFrame(step);
  };
  for (const event of CANCEL_EVENTS) {
    frame.addEventListener(event, carry.cancel, { passive: true });
  }
  active = carry;
  handle = platform.requestFrame(step);
}
