import { expect, it } from "vitest";

import { motionExceedsThreshold } from "./dragUtils";

it("starts a mouse drag past 4px and a touch or pen drag past 10px", () => {
  const start: [number, number] = [100, 100];
  expect(motionExceedsThreshold(start, [104, 96], "mouse")).toBe(false);
  expect(motionExceedsThreshold(start, [105, 100], "mouse")).toBe(true);
  for (const pointerType of ["touch", "pen"]) {
    expect(motionExceedsThreshold(start, [108, 92], pointerType)).toBe(false);
    expect(motionExceedsThreshold(start, [100, 111], pointerType)).toBe(true);
  }
});
