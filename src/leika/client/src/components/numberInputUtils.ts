/** A number field's text as a finite number, or null for text still being
 * typed ("-", "1e", "") that would otherwise send NaN. */
export function finiteNumberOrNull(text: string): number | null {
  const parsed = text === "" ? NaN : Number(text);
  return Number.isFinite(parsed) ? parsed : null;
}
