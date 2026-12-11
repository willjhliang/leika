import { prefersReducedMotion } from "@/utils/motion";

const PIXELS_PER_SECOND = 40;
const START_DELAY_MS = 500;
const PAUSE_MS = 500;

export type HoverScrollCycle = ReturnType<typeof startHoverScrollCycle>;
export type InputFocusViewportReset = { cancel(): void };

/** Restore an input's viewport on the next two frames while `shouldReset`
 * holds. Focus fires before Firefox and WebKit finish revealing the caret, and
 * WebKit may adjust once more in the following rendering update. */
export function scheduleInputFocusViewportReset({
  reset,
  shouldReset,
}: {
  reset: () => void;
  shouldReset: () => boolean;
}): InputFocusViewportReset {
  let remaining = 2;
  let frame = 0;
  const step = () => {
    if (!shouldReset()) return;
    reset();
    remaining -= 1;
    if (remaining > 0) frame = requestAnimationFrame(step);
  };
  frame = requestAnimationFrame(step);
  return { cancel: () => cancelAnimationFrame(frame) };
}

/** Rest at the start, travel to the end, rest, jump back, and repeat. Rests
 * are fixed times and travel a fixed speed, so a barely clipped option and a
 * long entry get the same reading time at either end.
 *
 * The surface measures its overflow and reports changes through
 * `reconcileMaximum`, which keeps the hover, so no frame forces layout.
 * `stop` releases the hover for good and is safe to call twice. */
export function startHoverScrollCycle({
  maximum: initialMaximum,
  setPosition,
  onStart,
  onStop,
  shouldStop,
}: {
  /** The overflow distance when the hover starts. */
  maximum: number;
  setPosition: (position: number) => void;
  onStart?: () => void;
  onStop?: () => void;
  /** Checked every frame; true ends the hover, as an input's focus does. */
  shouldStop?: () => boolean;
}) {
  let owned = true;
  let revealing = false;
  let reducedMotion = false;
  let frame = 0;
  let maximum = 0;
  let phase: "rest" | "moving" | "end" = "rest";
  let position = 0;
  let previous = 0;
  let restUntil = 0;

  const draw = (next: number) => {
    position = next;
    setPosition(next);
  };
  const rest = (next: "rest" | "end", now: number, ms: number) => {
    phase = next;
    restUntil = now + ms;
  };
  const schedule = () => {
    if (revealing && !reducedMotion && frame === 0) {
      frame = requestAnimationFrame(tick);
    }
  };

  const reveal = () => {
    revealing = true;
    reducedMotion = prefersReducedMotion();
    draw(0);
    onStart?.();
    if (reducedMotion) draw(maximum);
    previous = performance.now();
    rest("rest", previous, START_DELAY_MS);
    schedule();
  };

  const conceal = () => {
    if (!revealing) return;
    revealing = false;
    cancelAnimationFrame(frame);
    frame = 0;
    onStop?.();
  };

  const stop = () => {
    owned = false;
    conceal();
  };

  function tick(now: number) {
    frame = 0;
    if (shouldStop?.()) {
      stop();
      return;
    }
    const elapsed = Math.min(Math.max(0, now - previous), 64);
    previous = now;
    if (phase === "moving") {
      const step = PIXELS_PER_SECOND * (elapsed / 1000);
      draw(Math.min(maximum, position + step));
      if (position >= maximum) rest("end", now, PAUSE_MS);
    } else if (now >= restUntil && phase === "rest") {
      phase = "moving";
    } else if (now >= restUntil) {
      draw(0);
      rest("rest", now, PAUSE_MS);
    }
    schedule();
  }

  const reconcileMaximum = (next: number) => {
    if (!owned) return;
    maximum = Number.isFinite(next) ? Math.max(0, next) : 0;
    if (maximum <= 1) {
      if (revealing) draw(0);
      conceal();
    } else if (!revealing) {
      reveal();
    } else if (reducedMotion) {
      draw(maximum);
    } else if (phase === "end" && maximum > position) {
      // New text or a narrower box adds distance: travel on from the old end.
      phase = "moving";
      previous = performance.now();
      schedule();
    } else {
      if (position > maximum) draw(maximum);
      // The end moved back to or behind the travelling text: rest there.
      if (phase === "moving" && position >= maximum) {
        rest("end", performance.now(), PAUSE_MS);
      }
    }
  };

  reconcileMaximum(initialMaximum);
  return { reconcileMaximum, stop };
}
