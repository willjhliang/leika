import { describe, expect, it } from "vitest";

import {
  defaultMarks,
  markLabelMaxWidths,
  snapSliderValue,
} from "./sliderValues";

describe("snapSliderValue", () => {
  it.each([
    ["snaps from a non-zero minimum", 0.52, 0.1, 1.1, 0.5],
    ["keeps an exact endpoint", 1.1, 0.1, 1.1, 1.1],
    ["clamps below", -1, 0.1, 1.1, 0.1],
    ["clamps above", 2, 0.1, 1.1, 1.1],
    ["returns the minimum of a zero-width range", 0.75, 4, 4, 4],
  ])("%s", (_name, value, min, max, expected) => {
    expect(snapSliderValue(value, min, max, 0.2)).toBe(expected);
  });

  it.each([
    ["drops floating-point noise", 0.68, 0, 1, 0.1, 0.7],
    ["keeps steps finer than seven decimals", 3.2e-8, 1e-8, 1e-6, 1e-8, 3e-8],
  ])("%s", (_name, value, min, max, step, expected) => {
    expect(snapSliderValue(value, min, max, step)).toBe(expected);
  });
});

describe("defaultMarks", () => {
  it("labels the ends with their values", () => {
    expect(defaultMarks(1e-8, 123456.789)).toEqual([
      { value: 1e-8, label: 1e-8 },
      { value: 123456.789, label: 123456.789 },
    ]);
  });
});

describe("markLabelMaxWidths", () => {
  it.each([
    ["labels that do not meet keep their room", [0, 100], [40, 10], [100, 100]],
    [
      "spaced labels keep their room",
      [0, 50, 100],
      [20, 20, 20],
      [100, 100, 100],
    ],
    ["a lone label is capped by the track", [50], [400], [100]],
    ["stacked labels get nothing", [30, 30], [20, 20], [0, 0]],
  ])("%s", (_name, positions, natural, expected) => {
    expect(markLabelMaxWidths(positions, natural)).toEqual(expected);
  });

  it("splits a contested gap in proportion to what each wanted", () => {
    const [left, right] = markLabelMaxWidths([0, 100], [100, 50]);
    expect(left).toBeCloseTo((100 * 100) / 150, 10);
    expect(right).toBeCloseTo((100 * 50) / 150, 10);
    const [long, short] = markLabelMaxWidths([0, 20], [80, 20]);
    expect(long / short).toBeCloseTo(4, 10);
  });

  it("cuts back only the pair that collides", () => {
    const widths = markLabelMaxWidths([0, 20, 100], [40, 40, 5]);
    expect(widths[0]).toBeLessThan(40);
    expect(widths[1]).toBeLessThan(40);
    expect(widths[2]).toBe(100);
  });

  it("reads neighbors by position rather than by the order given", () => {
    const inOrder = markLabelMaxWidths([0, 50, 100], [80, 80, 80]);
    const shuffled = markLabelMaxWidths([100, 0, 50], [80, 80, 80]);
    expect(shuffled).toEqual([inOrder[2], inOrder[0], inOrder[1]]);
  });
});
