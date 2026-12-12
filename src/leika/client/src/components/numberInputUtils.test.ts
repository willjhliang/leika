import { describe, expect, it } from "vitest";

import {
  finiteNumberOrNull,
  formatNumber,
  significant,
} from "./numberInputUtils";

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

describe("formatNumber", () => {
  it.each([
    [0.1 + 0.2, 15, "0.3"],
    [3e-7, 15, "3e-7"],
    [1e-6, 15, "0.000001"],
    [1.2e21, 15, "1.2e21"],
    [-12_345_678.901234, 15, "-12345678.901234"],
    // A whole number a double holds exactly keeps every digit.
    [2 ** 53 - 1, 15, "9007199254740991"],
    [-(2 ** 53 - 1), 6, "-9007199254740991"],
    [123456.789, 6, "123457"],
    [1e-8, 6, "1e-8"],
  ])("writes %d to at most %d digits as %s", (value, digits, expected) => {
    expect(formatNumber(value, digits)).toBe(expected);
  });

  /** Text of at most `count` characters fits. */
  const within = (count: number) => (text: string) => text.length <= count;

  it.each([
    // Fewer digits after the point, while digits before it fit.
    [-12_345_678.901234, 13, "-12345678.901"],
    [0.000123456789, 8, "1.235e-4"],
    // Exponent notation for what plain notation cannot round to fit.
    [1e9, 4, "1e9"],
    [-1e9, 4, "-1e9"],
    [123456.789, 5, "1.2e5"],
    [1e-6, 4, "1e-6"],
    [2 ** 53 - 1, 12, "9.0071993e15"],
    [175_000_000_000, 6, "1.8e11"],
    // Never a plain number whose rounding zeroed digits before the point.
    [123456.789, 6, "123457"],
    [1234567.8, 6, "1.23e6"],
  ])("fits %d into %d characters as %s", (value, count, expected) => {
    expect(formatNumber(value, 15, within(count))).toBe(expected);
  });

  it("writes the shortest text when none fits", () => {
    expect(formatNumber(-123456.789, 15, within(2))).toBe("-1e5");
  });
});
