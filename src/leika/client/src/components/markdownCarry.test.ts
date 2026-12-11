import { afterEach, describe, expect, it, vi } from "vitest";

import {
  cancelMarkdownCarry,
  MARKDOWN_CARRY_DURATION_MS as DURATION,
  MARKDOWN_CARRY_SETTLEMENT_FRAMES,
  startMarkdownCarry,
  type MarkdownCarryPlatform,
} from "./markdownCarry";

/** A 100px frame over 1,000px of document, and a target at `top`. */
function elements(top: number) {
  const frame = new EventTarget() as HTMLElement;
  const live = { top, frame: true, target: true };
  Object.defineProperties(frame, {
    clientHeight: { value: 100 },
    scrollHeight: { value: 1_000 },
    scrollTop: { writable: true, value: 0 },
    getBoundingClientRect: { value: () => ({ top: 0 }) },
    isConnected: { get: () => live.frame },
  });
  const target = {
    getBoundingClientRect: () => ({ top: live.top - frame.scrollTop }),
    get isConnected() {
      return live.target;
    },
  } as unknown as HTMLElement;
  return { frame, target, live };
}

/** Animation frames run by hand, oldest first. */
function fakeFrames() {
  let next = 0;
  const callbacks = new Map<number, (now: number) => void>();
  const platform: MarkdownCarryPlatform = {
    now: () => 0,
    requestFrame: (callback) => {
      callbacks.set(++next, callback);
      return next;
    },
    cancelFrame: (handle) => callbacks.delete(handle),
  };
  const run = (now: number) => {
    const [handle, callback] = callbacks.entries().next().value!;
    callbacks.delete(handle);
    callback(now);
  };
  return { callbacks, platform, run };
}

afterEach(() => {
  cancelMarkdownCarry();
  vi.restoreAllMocks();
});

describe("markdown carry", () => {
  it("tracks layout changes during animation and bounded settlement", () => {
    const { frame, target, live } = elements(500);
    const { callbacks, platform, run } = fakeFrames();
    startMarkdownCarry(frame, target, {}, platform);
    expect(callbacks.size).toBe(1);

    run(DURATION / 2);
    expect(frame.scrollTop).toBe(437.5);
    live.top = 700;
    run(DURATION);
    expect(frame.scrollTop).toBe(700);
    expect(callbacks.size).toBe(1);

    live.top = 760;
    run(DURATION + 16);
    expect(frame.scrollTop).toBe(760);
    for (let at = 2; at <= MARKDOWN_CARRY_SETTLEMENT_FRAMES; at += 1)
      run(DURATION + at * 16);
    expect(callbacks.size).toBe(0);
  });

  it("stops at the settlement cap while the target keeps moving", () => {
    // A streaming document can move the target every frame; only the cap
    // ends the frame loop then.
    const { frame, target, live } = elements(500);
    const { callbacks, platform, run } = fakeFrames();
    startMarkdownCarry(frame, target, {}, platform);
    run(DURATION);
    for (let at = 1; at <= MARKDOWN_CARRY_SETTLEMENT_FRAMES; at += 1) {
      expect(callbacks.size).toBe(1);
      live.top = 500 + at * 10;
      run(DURATION + at * 16);
    }
    expect(callbacks.size).toBe(0);
  });

  it("clamps the live destination to the scrolling range", () => {
    const { frame, target } = elements(2_000);
    const { platform, run } = fakeFrames();
    startMarkdownCarry(frame, target, {}, platform);
    run(DURATION);
    expect(frame.scrollTop).toBe(900);
  });

  it("a stale callback cannot clear or reschedule a newer carry", () => {
    const { callbacks, platform } = fakeFrames();
    const first = elements(100);
    startMarkdownCarry(first.frame, first.target, {}, platform);
    const stale = callbacks.get(1)!;
    const second = elements(200);
    startMarkdownCarry(second.frame, second.target, {}, platform);
    stale(DURATION);
    expect(callbacks.size).toBe(1);
  });

  it("renderer cleanup cancels only its own carry", () => {
    const [first, second] = [{}, {}];
    const { callbacks, platform } = fakeFrames();
    const { frame, target } = elements(100);
    startMarkdownCarry(frame, target, first, platform);
    cancelMarkdownCarry(first);
    expect(callbacks.size).toBe(0);

    startMarkdownCarry(frame, target, second, platform);
    cancelMarkdownCarry(first);
    expect(callbacks.size).toBe(1);
    cancelMarkdownCarry(second);
    expect(callbacks.size).toBe(0);
  });

  it.each([
    ["the reader's wheel", "wheel"],
    ["the reader's touch", "touchstart"],
    ["the reader's pointer", "pointerdown"],
    ["the reader's key", "keydown"],
    ["the frame disconnecting", "frame"],
    ["the target disconnecting", "target"],
  ] as const)("%s cancels it and removes its listeners", (_, cause) => {
    const { frame, target, live } = elements(100);
    const add = vi.spyOn(frame, "addEventListener");
    const remove = vi.spyOn(frame, "removeEventListener");
    const { callbacks, platform, run } = fakeFrames();
    startMarkdownCarry(frame, target, {}, platform);
    if (cause === "frame" || cause === "target") {
      live[cause] = false;
      run(16);
    } else {
      frame.dispatchEvent(new Event(cause));
      expect(add).toHaveBeenCalledWith(cause, expect.any(Function), {
        passive: true,
      });
    }
    expect(callbacks.size).toBe(0);
    expect(remove).toHaveBeenCalledTimes(4);
  });
});
