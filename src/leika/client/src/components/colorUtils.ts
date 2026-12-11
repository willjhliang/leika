/** Channels in [0, 255]; an RGBA color's alpha is in [0, 255] too. */
export type Rgb = [number, number, number];
export type Rgba = [number, number, number, number];
/** Hue in degrees; saturation and value in percent. */
export type Hsv = { h: number; s: number; v: number };

const clamp = (value: number, low: number, high: number) =>
  Math.max(low, Math.min(high, value));

const RGB = /^rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)$/i;
const RGBA =
  /^rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+(?:\.\d*)?|\.\d+)\s*\)$/i;
const HEX = /^#([\da-f]{3,4}|[\da-f]{6}|[\da-f]{8})$/i;

/** Parse `rgb()`, `rgba()` or 3, 4, 6 or 8-digit hex; alpha defaults to
 * opaque. Out-of-range channels make it unparseable. */
export function parseColor(text: string): Rgba | null {
  const value = text.trim();
  const css = value.match(RGBA) ?? value.match(RGB);
  if (css !== null) {
    const channels = css.slice(1, 4).map(Number);
    const alpha = css[4] === undefined ? 1 : Number(css[4]);
    if (channels.some((channel) => channel > 255) || alpha > 1) return null;
    return [...channels, Math.round(alpha * 255)] as Rgba;
  }
  const hex = value.match(HEX)?.[1];
  if (hex === undefined) return null;
  const pairs =
    hex.length <= 4
      ? [...hex].map((digit) => digit + digit)
      : hex.match(/../g)!;
  const channels = pairs.map((pair) => Number.parseInt(pair, 16));
  return (channels.length === 4 ? channels : [...channels, 255]) as Rgba;
}

/** `rgb(r, g, b)`, or with `alpha` `rgba(r, g, b, a)` at two decimals. */
export function cssColor([r, g, b, a]: Rgba, alpha: boolean): string {
  return alpha
    ? `rgba(${r}, ${g}, ${b}, ${(a / 255).toFixed(2)})`
    : `rgb(${r}, ${g}, ${b})`;
}

/** `#rrggbb`, as a native color input reads it. */
export function hexColor(rgb: readonly number[]): string {
  const hex = rgb
    .slice(0, 3)
    .map((channel) => channel.toString(16).padStart(2, "0"));
  return `#${hex.join("")}`;
}

export function rgbToHsv(rgb: Rgb): Hsv {
  const [red, green, blue] = rgb.map((channel) => clamp(channel, 0, 255) / 255);
  const max = Math.max(red, green, blue);
  const delta = max - Math.min(red, green, blue);
  let hue = 0;
  if (delta !== 0) {
    if (max === red) hue = 60 * (((green - blue) / delta) % 6);
    else if (max === green) hue = 60 * ((blue - red) / delta + 2);
    else hue = 60 * ((red - green) / delta + 4);
  }
  return {
    h: (hue + 360) % 360,
    s: max === 0 ? 0 : (delta / max) * 100,
    v: max * 100,
  };
}

export function hsvToRgb({ h, s, v }: Hsv): Rgb {
  const hue = ((h % 360) + 360) % 360;
  const value = clamp(v, 0, 100) / 100;
  const chroma = value * (clamp(s, 0, 100) / 100);
  const second = chroma * (1 - Math.abs(((hue / 60) % 2) - 1));
  const sector = [
    [chroma, second, 0],
    [second, chroma, 0],
    [0, chroma, second],
    [0, second, chroma],
    [second, 0, chroma],
    [chroma, 0, second],
  ][Math.floor(hue / 60)];
  return sector.map((channel) =>
    Math.round((channel + value - chroma) * 255),
  ) as Rgb;
}

/** Hue, saturation and lightness in degrees and percent, through HSV. */
export function rgbToHsl(rgb: Rgb): [number, number, number] {
  const { h, s, v } = rgbToHsv(rgb);
  const value = v / 100;
  const lightness = value * (1 - s / 200);
  const room = Math.min(lightness, 1 - lightness);
  const saturation = room === 0 ? 0 : (value - lightness) / room;
  return [h, saturation * 100, lightness * 100];
}

export function hslToRgb([h, s, l]: [number, number, number]): Rgb {
  const lightness = clamp(l, 0, 100) / 100;
  const value =
    lightness + (clamp(s, 0, 100) / 100) * Math.min(lightness, 1 - lightness);
  return hsvToRgb({
    h,
    s: value === 0 ? 0 : 200 * (1 - lightness / value),
    v: value * 100,
  });
}

/** WCAG relative luminance, in [0, 1]. */
function relativeLuminance(rgb: readonly number[]): number {
  const [red, green, blue] = rgb.map((channel) => {
    const linear = channel / 255;
    return linear <= 0.03928
      ? linear / 12.92
      : Math.pow((linear + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

/** The readable `--primary-foreground` for an accent: one of the two neutrals
 * `index.css` uses. Dark text starts at luminance 0.4, well past the 0.179
 * contrast crossover, so saturated mid-tones keep the white text convention
 * expects; nothing at body size is printed on the accent. */
export function accentForeground(accent: string): string {
  const rgba = parseColor(accent);
  return rgba !== null && relativeLuminance(rgba.slice(0, 3)) > 0.4
    ? "oklch(0.205 0 0)"
    : "oklch(0.985 0 0)";
}

export function colorEqual(
  a: readonly number[],
  b: readonly number[],
): boolean {
  return (
    a.length === b.length && a.every((channel, index) => channel === b[index])
  );
}
