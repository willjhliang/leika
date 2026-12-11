import { describe, it, expect } from "vitest";
import * as color from "./colorUtils";

const rgbOf = (hex: string) => color.parseColor(hex)!.slice(0, 3) as color.Rgb;

describe("parseColor", () => {
  it.each([
    ["rgb(1, 2, 3)", [1, 2, 3, 255]],
    ["rgba(1, 2, 3, 1)", [1, 2, 3, 255]],
    [" RGBA(1,2,3,.5) ", [1, 2, 3, 128]],
    ["#f00", [255, 0, 0, 255]],
    ["#f00f", [255, 0, 0, 255]],
    ["#0a141e", [10, 20, 30, 255]],
    ["#0a141e80", [10, 20, 30, 128]],
    ["not a color", null],
    ["rgb(1, 2, 3) trailing", null],
    ["rgb(256, 2, 3)", null],
    ["rgb(1, 2, 3, 0.5)", null],
    ["rgba(1, 2, 3)", null],
    ["rgba(1, 2, 999, 0.5)", null],
    ["rgba(1, 2, 3, 1.1)", null],
    ["#12345", null],
  ])("parses %s", (text, rgba) => {
    expect(color.parseColor(text)).toEqual(rgba);
  });
});

describe("color text", () => {
  it("writes CSS with alpha at two decimals, and hex without alpha", () => {
    expect(color.cssColor([10, 20, 30, 128], false)).toBe("rgb(10, 20, 30)");
    expect(color.cssColor([10, 20, 30, 128], true)).toBe(
      "rgba(10, 20, 30, 0.50)",
    );
    expect(color.hexColor([0, 170, 255, 128])).toBe("#00aaff");
  });

  it.each([
    ["rgb(255, 243, 176)", "oklch(0.205 0 0)"],
    ["rgb(52, 120, 246)", "oklch(0.985 0 0)"],
    ["not a color", "oklch(0.985 0 0)"],
  ])("gives the accent %s the foreground %s", (accent, foreground) => {
    expect(color.accentForeground(accent)).toBe(foreground);
  });

  it("compares channel for channel", () => {
    expect(color.colorEqual([1, 2, 3], [1, 2, 3])).toBe(true);
    expect(color.colorEqual([1, 2, 3, 4], [1, 2, 3, 5])).toBe(false);
    expect(color.colorEqual([1, 2, 3], [1, 2, 3, 255])).toBe(false);
  });
});

describe("picker color conversions", () => {
  it.each(["#ff0000", "#3478f6", "#0a141e", "#ffffff", "#000000"])(
    "round-trips %s through HSV",
    (hex) => {
      expect(color.hsvToRgb(color.rgbToHsv(rgbOf(hex)))).toEqual(rgbOf(hex));
    },
  );

  it.each([
    ["#ff0000", [0, 100, 50]],
    ["#00ff00", [120, 100, 50]],
    ["#0000ff", [240, 100, 50]],
    ["#ffffff", [0, 0, 100]],
    ["#000000", [0, 0, 0]],
  ])("converts %s to and from HSL %j", (hex, hsl) => {
    expect(color.rgbToHsl(rgbOf(hex))).toEqual(hsl);
    expect(color.hslToRgb(hsl)).toEqual(rgbOf(hex));
  });

  it.each([
    [[0, 0, 50], "#808080"],
    [[360, 100, 50], "#ff0000"],
  ])("converts HSL %j to %s", (hsl, hex) => {
    expect(color.hslToRgb(hsl)).toEqual(rgbOf(hex));
  });
});
