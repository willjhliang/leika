import { describe, expect, it } from "vitest";

import { finiteNumberOrNull, significant } from "./numberInputUtils";

describe("finiteNumberOrNull", () => {
  it.each([
    ["0", 0],
    ["-3.5", -3.5],
    ["1e3", 1000],
    ["1.", 1],
  ])("reads %s as a number", (text, expected) => {
    expect(finiteNumberOrNull(text)).toBe(expected);
  });

  it.each(["", "-", ".", "1e", "1.2.3", "abc", "-.", "Infinity"])(
    "ignores %j while it is being typed",
    (text) => {
      expect(finiteNumberOrNull(text)).toBeNull();
    },
  );
});

describe("significant", () => {
  it.each([
    [0.1 + 0.2, 15, "0.3"],
    [1e-8, 15, "1e-8"],
    [1.2e21, 15, "1.2e+21"],
    [0.70710678, 15, "0.70710678"],
    [123456.789, 6, "123457"],
    [1e-6, 6, "0.000001"],
  ])("writes %d to %d digits as %s", (value, digits, expected) => {
    expect(String(significant(value, digits))).toBe(expected);
  });
});
