import { bindPointerGesture, tryCapture, tryRelease } from "../pointerGesture";

/** An entry held by the pointer. Rows are uniform and do not move under a
 * drag, so the geometry is read once, at the press. */
export type EntryDrag = {
  /** The entry in hand, by its place in the list. */
  entry: number;
  /** The first row's middle, and the distance from one row to the next (not
   * the row height: hugging rows share a border). */
  origin: number;
  stride: number;
  /** Where the pointer is, and where in its row it took hold, so the entry
   * travels with the cursor instead of jumping its middle to it. */
  pointerY: number;
  grab: number;
};

/** Where the held entry would land and how far it is lifted from its own row,
 * and meanwhile the slot each row is drawn in and its offset from home. */
export function dragLayout(drag: EntryDrag, count: number) {
  const { entry, origin, stride } = drag;
  const restingAt = (place: number) => origin + place * stride;
  const middle = Math.min(
    Math.max(drag.pointerY - drag.grab, restingAt(0)),
    restingAt(count - 1),
  );
  const landing = Math.round((middle - origin) / stride);
  /** The held row sits at its landing; the rows it passed step back by one. */
  const slotOf = (place: number) => {
    if (place === entry) return landing;
    if (place > entry && place <= landing) return place - 1;
    if (place < entry && place >= landing) return place + 1;
    return place;
  };
  const lift = middle - restingAt(entry);
  return {
    landing,
    lift,
    slotOf,
    offsetOf: (place: number) =>
      place === entry ? lift : (slotOf(place) - place) * stride,
  };
}

/** Move one entry to another place, as a new array. */
export function moveEntry<T>(entries: readonly T[], from: number, to: number) {
  const next = [...entries];
  const [moved] = next.splice(from, 1);
  next.splice(to, 0, moved);
  return next;
}

/** Follow the pointer holding an entry: `draw` each move, then `drop` with the
 * last position and whether it was released rather than cancelled (by the
 * browser or Escape). The position is kept here, outside React, so a release
 * in the same turn as a move lands where the pointer is. Returns an abort,
 * which ends the drag without a drop. */
export function holdEntry(
  grip: Element,
  pointerId: number,
  held: EntryDrag,
  draw: (drag: EntryDrag | null) => void,
  drop: (drag: EntryDrag, released: boolean) => void,
): () => void {
  const end = () => {
    detach();
    tryRelease(grip, pointerId);
    draw(null);
  };
  tryCapture(grip, pointerId);
  const detach = bindPointerGesture(
    (event) => {
      held = { ...held, pointerY: event.clientY };
      draw(held);
    },
    (_event, cancelled) => {
      end();
      drop(held, !cancelled);
    },
    pointerId,
  );
  draw(held);
  return end;
}
