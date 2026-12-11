import { afterEach, describe, expect, it, vi } from "vitest";

const motion = vi.hoisted(() => ({
  prefersReducedMotion: vi.fn(() => false),
}));
vi.mock("@/utils/motion", () => motion);

import {
  scheduleInputFocusViewportReset,
  startHoverScrollCycle,
} from "./hoverScroll";

/** A fake clock and frame queue: `advance(t)` runs the oldest frame at `t`. */
function installFrames() {
  const callbacks = new Map<number, FrameRequestCallback>();
  let requested = 0;
  let now = 0;
  vi.stubGlobal("performance", { now: () => now });
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => {
    callbacks.set(++requested, callback);
    return requested;
  });
  vi.stubGlobal("cancelAnimationFrame", (frame: number) =>
    callbacks.delete(frame),
  );
  return {
    callbacks,
    requested: () => requested,
    advance(time: number) {
      now = time;
      const [frame, callback] = callbacks.entries().next().value!;
      callbacks.delete(frame);
      callback(time);
    },
  };
}

/** A cycle whose drawing is logged: positions, and "start" and "stop". */
function startLogged(maximum: number, shouldStop?: () => boolean) {
  const frames = installFrames();
  const log: (number | string)[] = [];
  const logged = () => log.join(" ");
  const cycle = startHoverScrollCycle({
    maximum,
    setPosition: (position) => log.push(position),
    onStart: () => log.push("start"),
    onStop: () => log.push("stop"),
    shouldStop,
  });
  return { frames, log, logged, cycle };
}

afterEach(() => {
  vi.unstubAllGlobals();
  motion.prefersReducedMotion.mockReturnValue(false);
});

describe("startHoverScrollCycle", () => {
  // A step runs the next frame at that time or reconciles a new `max`.
  it.each<[string, number, (number | { max: number })[], number[]]>([
    [
      "rests 500 ms, travels, rests at the end, resets, and repeats",
      2,
      [499, 500, 564, 1063, 1064, 1563, 1564, 1628],
      [0, 0, 2, 2, 0, 0, 0, 2],
    ],
    ["travels 40 px/s over a short distance", 8, [500, 516], [0, 0.64]],
    ["travels 40 px/s over a long distance", 80, [500, 516], [0, 0.64]],
    ["caps a long frame at 64 ms", 80, [500, 900], [0, 2.56]],
    [
      "travels on from the old end when overflow grows, then rests afresh",
      2,
      [500, 550, { max: 10 }, 566, 630, 694, 750, 1249, 1250],
      [0, 2, 2, 2.64, 5.2, 7.76, 10, 10, 0],
    ],
    [
      "clamps and rests when overflow shrinks under the travel",
      80,
      [500, 564, { max: 2 }, 1063, 1064],
      [0, 2.56, 2, 2, 0],
    ],
  ])("%s", (_name, maximum, steps, positions) => {
    const { frames, log, cycle } = startLogged(maximum);
    steps.forEach((step, index) => {
      if (typeof step === "number") frames.advance(step);
      else cycle.reconcileMaximum(step.max);
      const last = log.findLast((entry) => typeof entry === "number");
      expect(last).toBeCloseTo(positions[index]);
    });
    cycle.stop();
    expect(frames.callbacks.size).toBe(0);
  });

  it("keeps the hover while overflow vanishes and returns", () => {
    const { frames, logged, cycle } = startLogged(1);
    expect(logged()).toBe("");
    cycle.reconcileMaximum(8);
    expect(logged()).toBe("0 start");
    expect(frames.callbacks.size).toBe(1);
    cycle.reconcileMaximum(0);
    expect(logged()).toBe("0 start 0 stop");
    expect(frames.callbacks.size).toBe(0);
    cycle.reconcileMaximum(12);
    cycle.stop();
    cycle.stop();
    cycle.reconcileMaximum(20);
    expect(logged()).toBe("0 start 0 stop 0 start stop");
    expect(frames.callbacks.size).toBe(0);
  });

  it("jumps to the end under reduced motion, with no frames", () => {
    motion.prefersReducedMotion.mockReturnValue(true);
    const { frames, logged, cycle } = startLogged(24);
    cycle.reconcileMaximum(40);
    cycle.reconcileMaximum(0);
    cycle.reconcileMaximum(12);
    cycle.stop();
    expect(logged()).toBe("0 start 24 40 0 stop 0 start 12 stop");
    expect(frames.requested()).toBe(0);
  });

  it("ends for good on the first frame shouldStop holds", () => {
    let focused = false;
    const { frames, logged, cycle } = startLogged(80, () => focused);
    frames.advance(500);
    focused = true;
    frames.advance(516);
    cycle.reconcileMaximum(90);
    expect(logged()).toBe("0 start stop");
    expect(frames.callbacks.size).toBe(0);
  });
});

describe("scheduleInputFocusViewportReset", () => {
  it("resets on the two frames after focus while focus stays", () => {
    const frames = installFrames();
    const reset = vi.fn();
    let focused = true;
    scheduleInputFocusViewportReset({ reset, shouldReset: () => focused });
    expect(reset).not.toHaveBeenCalled();
    frames.advance(16);
    frames.advance(32);
    expect(reset).toHaveBeenCalledTimes(2);
    expect(frames.callbacks.size).toBe(0);

    scheduleInputFocusViewportReset({ reset, shouldReset: () => focused });
    focused = false;
    frames.advance(48);
    expect(reset).toHaveBeenCalledTimes(2);
    expect(frames.callbacks.size).toBe(0);

    focused = true;
    const pending = scheduleInputFocusViewportReset({
      reset,
      shouldReset: () => focused,
    });
    frames.advance(64);
    pending.cancel();
    expect(reset).toHaveBeenCalledTimes(3);
    expect(frames.callbacks.size).toBe(0);
  });
});
