/** Pointer travel (px, per axis) before a press counts as a drag. */
const MOTION_THRESHOLD_PX = 4;

/** Whether a press has moved far enough to count as a drag. */
export function motionExceedsThreshold(
  start: [number, number],
  end: [number, number],
): boolean {
  return (
    Math.abs(end[0] - start[0]) > MOTION_THRESHOLD_PX ||
    Math.abs(end[1] - start[1]) > MOTION_THRESHOLD_PX
  );
}
