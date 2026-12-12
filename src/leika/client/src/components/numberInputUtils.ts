/** A number field's text as a finite number, or null for text still being
 * typed ("-", "1e", "") that would otherwise send NaN. */
export function finiteNumberOrNull(text: string): number | null {
  const parsed = text === "" ? NaN : Number(text);
  return Number.isFinite(parsed) ? parsed : null;
}

/** `value` to `digits` significant digits, which drops floating-point noise:
 * 0.1 + 0.2 is 0.3. Fields show 15, all a double holds reliably. */
export function significant(value: number, digits = 15): number {
  return Number(value.toPrecision(digits));
}
