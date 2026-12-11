import { describe, it, expect } from "vitest";
import {
  accentForeground,
  colorEqual,
  cssColor,
  hexColor,
  hslToRgb,
  hsvToRgb,
  parseColor,
  rgbToHsl,
  rgbToHsv,
} from "./colorUtils";

describe("parseColor", () => {
  it.each([
    ["rgb(1, 2, 3)", [1, 2, 3, 255]],
    ["rgba(1, 2, 3, 1)", [1, 2, 3, 255]],
    ["rgba(1, 2, 3, 0.5)", [1, 2, 3, 128]],
    ["#f00", [255, 0, 0, 255]],
    ["#f00f", [255, 0, 0, 255]],
    ["#0a141e", [10, 20, 30, 255]],
    ["#0a141e80", [10, 20, 30, 128]],
  ])("parses %s", (text, rgba) => {
    expect(parseColor(text)).toEqual(rgba);
  });

  it.each([
    "not a color",
    "rgb(1, 2, 3) trailing",
    "rgb(256, 2, 3)",
    "rgba(1, 2, 999, 0.5)",
    "rgba(1, 2, 3, 1.1)",
    "#12345",
  ])("rejects %s", (text) => {
    expect(parseColor(text)).toBeNull();
  });
});

describe("color text", () => {
  it("writes CSS with alpha at two decimals, and hex without alpha", () => {
    expect(cssColor([10, 20, 30, 128], false)).toBe("rgb(10, 20, 30)");
    expect(cssColor([10, 20, 30, 128], true)).toBe("rgba(10, 20, 30, 0.50)");
    expect(hexColor([0, 170, 255, 128])).toBe("#00aaff");
  });

  it("picks dark text only for light accents", () => {
    expect(accentForeground("rgb(255, 243, 176)")).toBe("oklch(0.205 0 0)");
    expect(accentForeground("rgb(52, 120, 246)")).toBe("oklch(0.985 0 0)");
  });

  it("compares channel for channel", () => {
    expect(colorEqual([1, 2, 3], [1, 2, 3])).toBe(true);
    expect(colorEqual([1, 2, 3, 4], [1, 2, 3, 5])).toBe(false);
    expect(colorEqual([1, 2, 3], [1, 2, 3, 255])).toBe(false);
  });
});

describe("picker color conversions", () => {
  it("round-trips representative RGB colors through HSV", () => {
    for (const rgb of [
      [255, 0, 0],
      [52, 120, 246],
      [10, 20, 30],
      [255, 255, 255],
      [0, 0, 0],
    ] as const) {
      expect(hsvToRgb(rgbToHsv([...rgb]))).toEqual([...rgb]);
    }
  });

  it("converts RGB to expected HSL channels", () => {
    expect(rgbToHsl([255, 0, 0])).toEqual([0, 100, 50]);
    expect(rgbToHsl([255, 255, 255])).toEqual([0, 0, 100]);
    expect(rgbToHsl([0, 0, 0])).toEqual([0, 0, 0]);
  });

  it("converts HSL channels to expected RGB colors", () => {
    expect(hslToRgb([0, 100, 50])).toEqual([255, 0, 0]);
    expect(hslToRgb([120, 100, 50])).toEqual([0, 255, 0]);
    expect(hslToRgb([240, 100, 50])).toEqual([0, 0, 255]);
    expect(hslToRgb([0, 0, 50])).toEqual([128, 128, 128]);
    expect(hslToRgb([360, 100, 50])).toEqual([255, 0, 0]);
  });
});
