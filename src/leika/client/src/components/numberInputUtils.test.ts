import { describe, expect, it } from "vitest";

import { finiteNumberOrNull } from "./numberInputUtils";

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
