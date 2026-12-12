/** A number field's text as a finite number, or null for text still being
 * typed ("-", "1e", "") that would otherwise send NaN. */
export function finiteNumberOrNull(text: string): number | null {
  const parsed = text === "" ? NaN : Number(text);
  return Number.isFinite(parsed) ? parsed : null;
}

/** `value` to `digits` significant digits, which drops floating-point noise:
 * 0.1 + 0.2 is 0.3. */
export function significant(value: number, digits = 15): number {
  return Number(value.toPrecision(digits));
}

/** `value` as text, with as many significant digits as `fits`: at most
 * `digits`, 15 being all a double holds reliably, or every digit of a whole
 * number it holds exactly. Where the plain form does not fit, the text
 * rounds away digits after the point or switches to exponent notation
 * (1.2e5), as a spreadsheet does, rather than cut digits off; plain notation
 * never rounds away a digit before the point, which would read as a zero.
 * Text that fits nowhere is the shortest. A number field reads every form. */
export function formatNumber(
  value: number,
  digits = 15,
  fits: (text: string) => boolean = () => true,
): string {
  if (!Number.isFinite(value)) return String(value);
  const most = Number.isSafeInteger(value)
    ? Math.max(digits, String(Math.abs(value)).length)
    : digits;
  let shortest = "";
  for (let precision = most; precision >= 1; precision -= 1) {
    const rounded = significant(value, precision);
    const [mantissa, exponent] = rounded.toExponential().split("e");
    const forms = [`${mantissa}e${Number(exponent)}`];
    if (rounded === value || Math.abs(rounded) < 10 ** precision)
      forms.unshift(String(rounded).replace("e+", "e"));
    for (const text of forms) {
      if (fits(text)) return text;
      if (shortest === "" || text.length < shortest.length) shortest = text;
    }
  }
  return shortest;
}
