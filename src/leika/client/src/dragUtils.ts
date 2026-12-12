/** Pointer travel (px, per axis) before a press counts as a drag: more for a
 * finger or pen, which wobble as they press, than for a mouse. */
const MOTION_THRESHOLD_PX = { mouse: 4, other: 10 };

/** Whether a press by a `pointerType` pointer has moved far enough to count
 * as a drag. */
export function motionExceedsThreshold(
  start: [number, number],
  end: [number, number],
  pointerType: string,
): boolean {
  const threshold =
    pointerType === "mouse"
      ? MOTION_THRESHOLD_PX.mouse
      : MOTION_THRESHOLD_PX.other;
  return (
    Math.abs(end[0] - start[0]) > threshold ||
    Math.abs(end[1] - start[1]) > threshold
  );
}
