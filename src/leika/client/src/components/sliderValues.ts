import { significant } from "./numberInputUtils";

/** A mark on a slider's track, and its label: text, or a number that the
 * label writes in as many digits as fit. */
export type SliderMark = { value: number; label?: string | number | null };

const clamp = (value: number, min: number, max: number) =>
  Math.max(min, Math.min(max, value));

/** The range's own ends, for a slider whose caller named no marks, labeled
 * with their values. */
export function defaultMarks(min: number, max: number): SliderMark[] {
  return [min, max].map((value) => ({ value, label: value }));
}

/** How wide each mark's label may be, as a percentage of the track.
 *
 * A label at position p is pulled back by p% of its width, so it reaches
 * (100 - p)% of its width to the right and p% to the left. Neighbors keep
 * their natural widths unless their reaches overlap; then the gap between
 * them is split in proportion to what each wanted. `positions` are 0..100 in
 * any order; `naturalWidths` are content widths in the same units. */
export function markLabelMaxWidths(
  positions: number[],
  naturalWidths: number[],
): number[] {
  const order = positions
    .map((_, index) => index)
    .sort((a, b) => positions[a] - positions[b]);
  const widths = positions.map(() => 100);
  for (let place = 1; place < order.length; place += 1) {
    const [left, right] = [order[place - 1], order[place]];
    const [start, end] = [positions[left], positions[right]];
    const leftReach = ((naturalWidths[left] ?? 0) * (100 - start)) / 100;
    const rightReach = ((naturalWidths[right] ?? 0) * end) / 100;
    const wanted = leftReach + rightReach;
    if (wanted <= end - start) continue;
    const boundary = start + ((end - start) * leftReach) / wanted;
    if (start < 100) {
      widths[left] = Math.min(
        widths[left],
        ((boundary - start) * 100) / (100 - start),
      );
    }
    if (end > 0) {
      widths[right] = Math.min(widths[right], ((end - boundary) * 100) / end);
    }
  }
  return widths.map((width) => clamp(width, 0, 100));
}

/** Clamp to the range and snap to steps counted from its minimum. */
export function snapSliderValue(
  value: number,
  min: number,
  max: number,
  step: number,
) {
  if (!Number.isFinite(min) || !Number.isFinite(max) || max <= min) return min;
  const clamped = clamp(value, min, max);
  if (clamped === min || clamped === max) return clamped;
  const snapped =
    Number.isFinite(step) && step > 0
      ? min + Math.round((clamped - min) / step) * step
      : clamped;
  return clamp(significant(snapped), min, max);
}
