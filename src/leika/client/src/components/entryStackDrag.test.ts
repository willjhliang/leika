import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  dragLayout,
  holdEntry,
  moveEntry,
  type EntryDrag,
} from "./entryStackDrag";

// Three rows 24px apart, the first centered at 20, held by its middle.
const pressed: EntryDrag = {
  entry: 0,
  origin: 20,
  stride: 24,
  pointerY: 20,
  grab: 0,
};

describe("dragLayout", () => {
  it.each([
    // [entry, pointerY, landing, lift, slots of rows 0..2]
    [0, 20, 0, 0, [0, 1, 2]],
    // Past the middle of row 1, but nearer row 1 than row 2.
    [0, 50, 1, 30, [1, 0, 2]],
    [0, 68, 2, 48, [2, 0, 1]],
    // Dragged past either end, it stops at the end row.
    [0, 400, 2, 48, [2, 0, 1]],
    [2, -100, 0, -48, [1, 2, 0]],
    [1, 30, 0, -14, [1, 0, 2]],
  ])("holds entry %i at %i", (entry, pointerY, landing, lift, slots) => {
    const layout = dragLayout({ ...pressed, entry, pointerY }, 3);
    expect([layout.landing, layout.lift]).toEqual([landing, lift]);
    expect([0, 1, 2].map(layout.slotOf)).toEqual(slots);
    // The held row is lifted; the others are drawn at their slot.
    expect([0, 1, 2].map(layout.offsetOf)).toEqual(
      slots.map((slot, place) =>
        place === entry ? lift : (slot - place) * pressed.stride,
      ),
    );
  });

  it("keeps the grab offset, so the row does not jump to the pointer", () => {
    expect(dragLayout({ ...pressed, pointerY: 30, grab: 10 }, 3).lift).toBe(0);
  });
});

it.each([
  [0, 2, ["b", "c", "a"]],
  [2, 0, ["c", "a", "b"]],
  [1, 1, ["a", "b", "c"]],
])("moves entry %i to %i", (from, to, moved) => {
  const entries = ["a", "b", "c"];
  expect(moveEntry(entries, from, to)).toEqual(moved);
  expect(entries).toEqual(["a", "b", "c"]);
});

describe("holdEntry", () => {
  let listeners: Map<string, Set<(event: Event) => void>>;
  const dispatch = (type: string, event: object) =>
    [...(listeners.get(type) ?? [])].forEach((listener) =>
      listener({ type, ...event } as Event),
    );
  const listening = () =>
    [...listeners.values()].reduce((total, group) => total + group.size, 0);

  beforeEach(() => {
    listeners = new Map();
    vi.stubGlobal("window", {
      addEventListener(type: string, listener: (event: Event) => void) {
        listeners.set(type, (listeners.get(type) ?? new Set()).add(listener));
      },
      removeEventListener(type: string, listener: (event: Event) => void) {
        listeners.get(type)?.delete(listener);
      },
    });
    // Escape ends the drag with a synthetic pointercancel.
    vi.stubGlobal("PointerEvent", class {});
  });
  afterEach(() => vi.unstubAllGlobals());

  function hold() {
    const grip = {
      setPointerCapture: vi.fn(),
      releasePointerCapture: vi.fn(),
    } as unknown as Element;
    const draw = vi.fn();
    const drop = vi.fn();
    const abort = holdEntry(grip, 7, pressed, draw, drop);
    return { grip, draw, drop, abort };
  }

  it("drops at the latest move of the same turn, listening only in flight", () => {
    expect(listening()).toBe(0);
    const { grip, draw, drop } = hold();
    expect(grip.setPointerCapture).toHaveBeenCalledWith(7);
    expect(draw).toHaveBeenLastCalledWith(pressed);
    expect(listening()).toBe(4);

    // Moved and released before any render could replace the drawn value.
    dispatch("pointermove", { pointerId: 7, clientY: 68 });
    dispatch("pointerup", { pointerId: 7, clientY: 68 });
    expect(drop).toHaveBeenCalledExactlyOnceWith(
      { ...pressed, pointerY: 68 },
      true,
    );
    expect(draw).toHaveBeenLastCalledWith(null);
    expect(grip.releasePointerCapture).toHaveBeenCalledOnce();
    expect(listening()).toBe(0);
  });

  it.each([
    ["pointercancel", () => dispatch("pointercancel", { pointerId: 7 })],
    [
      "Escape",
      () => dispatch("keydown", { key: "Escape", preventDefault() {} }),
    ],
  ])("cancels exactly once on %s", (_name, cancel) => {
    const { draw, drop } = hold();
    // Another pointer is not the one holding the entry.
    dispatch("pointermove", { pointerId: 8, clientY: 68 });
    dispatch("pointerup", { pointerId: 8, clientY: 68 });
    expect(draw).toHaveBeenCalledOnce();
    expect(drop).not.toHaveBeenCalled();

    cancel();
    dispatch("pointerup", { pointerId: 7, clientY: 68 });
    expect(drop).toHaveBeenCalledExactlyOnceWith(pressed, false);
    expect(listening()).toBe(0);
  });

  it("aborts without a drop, as a replaced collection or unmount needs", () => {
    const { grip, draw, drop, abort } = hold();
    abort();
    dispatch("pointerup", { pointerId: 7, clientY: 68 });
    expect(drop).not.toHaveBeenCalled();
    expect(draw).toHaveBeenLastCalledWith(null);
    expect(grip.releasePointerCapture).toHaveBeenCalledOnce();
    expect(listening()).toBe(0);
  });
});
