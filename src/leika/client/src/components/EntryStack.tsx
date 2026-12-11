import { GripVerticalIcon, PlusIcon, XIcon } from "lucide-react";
import * as React from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { prefersReducedMotion } from "../utils/motion";
import {
  dragLayout,
  holdEntry,
  moveEntry,
  type EntryDrag,
} from "./entryStackDrag";

/** How long a row takes to travel, stepping aside or landing. */
const SLIDE_MS = 150;

/** One row as the stack draws it, which a drag can put at odds with where its
 * entry lives. */
export type EntryRow = {
  /** The entry's place in the list. */
  place: number;
  /** A number that stays with the entry as the stack moves it. Rows are keyed
   * by place and rewritten where they stand (two entries may read the same),
   * so stateful row contents key on this instead. */
  id: number;
  /** The place the row is drawn in while an entry is carried over it. */
  slot: number;
  /** Off the list: in hand, or still sliding to where it was dropped. */
  aloft: boolean;
  count: number;
};

/** The grip and remove stay mounted, for the tab order and the focus a
 * reorder hands on, but show only while the row is hovered or the keys are on
 * one of them (`:focus-visible`, so a finished drag does not keep them out). */
const CONTROLS = cn(
  "pointer-events-none opacity-0",
  "group-hover/entry:pointer-events-auto group-hover/entry:opacity-100",
  "has-[:focus-visible]:pointer-events-auto has-[:focus-visible]:opacity-100",
);
const CONTROL = cn(
  "flex h-full w-4 shrink-0 items-center justify-center rounded-sm",
  "text-muted-foreground hover:text-foreground",
  "outline-none focus-visible:text-foreground",
  "disabled:pointer-events-none disabled:opacity-50",
);

/** Where the rows sit: the first one's middle, and the row-to-row stride. */
function geometryOf(rows: HTMLElement[]) {
  const [first, next] = rows
    .slice(0, 2)
    .map((row) => row.getBoundingClientRect());
  return {
    origin: first.top + first.height / 2,
    stride: next === undefined ? first.height : next.top - first.top,
  };
}

/** A stack of entries the viewer can add to, remove from and reorder. Entries
 * are the caller's, drawn by `children`; the stack moves whole entries and
 * reports the array it now is. A drag only moves where rows are drawn, and the
 * reorder is reported once, when the entry lands. */
export function EntryStack<T>({
  items,
  commit,
  blank,
  disabled,
  frozen,
  children,
}: {
  items: readonly T[];
  commit: (next: T[]) => void;
  /** A new entry, made when the viewer presses Add. */
  blank: () => T;
  disabled: boolean;
  /** Fixes the length and order: no grips, removes or Add are drawn. */
  frozen: boolean;
  children: (item: T, row: EntryRow) => React.ReactNode;
}) {
  // Ids follow every change the stack makes. A length change it did not make
  // (from the server) says nothing of where entries went, so it renumbers.
  const ids = React.useRef<number[]>([]);
  const minted = React.useRef(0);
  if (ids.current.length !== items.length) {
    ids.current = items.map(
      (_, place) => ids.current[place] ?? minted.current++,
    );
  }
  const update = (nextIds: number[], next: T[]) => {
    ids.current = nextIds;
    commit(next);
  };
  const reorder = (from: number, to: number) =>
    update(moveEntry(ids.current, from, to), moveEntry(items, from, to));

  const rowsRef = React.useRef<HTMLDivElement>(null);
  const rows = () => [...(rowsRef.current?.children ?? [])] as HTMLElement[];
  const [drag, setDrag] = React.useState<EntryDrag | null>(null);
  const abortDrag = React.useRef<(() => void) | null>(null);
  // A drag holds entries by place. An update from the server can replace them
  // mid-flight, so it ends the drag before paint, without a drop; so does
  // unmounting.
  React.useLayoutEffect(
    () => () => {
      abortDrag.current?.();
      abortDrag.current = null;
    },
    [items, disabled, frozen],
  );
  // The row still sliding to where its entry now belongs, cleared only by its
  // own travel: a second move can start before the first lands.
  const [flying, setFlying] = React.useState<{
    place: number;
    travel: Animation;
  } | null>(null);

  /** Slide a row in from `from` pixels away; the move itself is done. */
  const slideIn = (place: number, from: number) =>
    from === 0 || prefersReducedMotion()
      ? undefined
      : rows()[place]?.animate(
          [{ transform: `translateY(${from}px)` }, { transform: "none" }],
          { duration: SLIDE_MS, easing: "ease" },
        );

  /** Hand the keyboard to the grip of the row an entry moved into -- ringed
   * for keys that go on working it, bare once a drag is done -- and keep the
   * row aloft until it lands, or it slides under the rows it crosses. */
  const land = (place: number, from: number, ringed: boolean) => {
    const grip = rows()[place]?.querySelector<HTMLElement>(
      "[data-leika-list-grip]",
    );
    grip?.focus({ focusVisible: ringed });
    const travel = slideIn(place, from);
    if (travel === undefined) return;
    setFlying({ place, travel });
    const landed = () =>
      setFlying((current) => (current?.travel === travel ? null : current));
    travel.finished.then(landed, landed);
  };

  const takeHold = (
    event: React.PointerEvent<HTMLButtonElement>,
    entry: number,
  ) => {
    if (event.button !== 0 || abortDrag.current !== null) return;
    // No text selection for the drag to paint, and no focus from the press,
    // which the grip takes itself so the arrow keys work afterwards.
    event.preventDefault();
    event.currentTarget.focus({ focusVisible: false });
    const { origin, stride } = geometryOf(rows());
    abortDrag.current = holdEntry(
      event.currentTarget,
      event.pointerId,
      {
        entry,
        origin,
        stride,
        pointerY: event.clientY,
        grab: event.clientY - (origin + entry * stride),
      },
      setDrag,
      (dropped, released) => {
        abortDrag.current = null;
        const { landing, lift } = dragLayout(dropped, items.length);
        const place = released ? landing : entry;
        if (place !== entry) reorder(entry, place);
        land(place, lift - (place - entry) * stride, false);
      },
    );
  };

  /** The same move from the keyboard. */
  const nudge = (event: React.KeyboardEvent, place: number) => {
    const step =
      event.key === "ArrowUp" ? -1 : event.key === "ArrowDown" ? 1 : 0;
    const to = place + step;
    if (step === 0 || to < 0 || to >= items.length) return;
    event.preventDefault();
    const { stride } = geometryOf(rows());
    reorder(place, to);
    // The two entries swap, so each slides in from the other's row.
    slideIn(place, step * stride);
    land(to, -step * stride, true);
  };

  // The closed hand belongs to the whole document while an entry is held: a
  // cursor that turned into a text beam would read as having let go.
  const dragging = drag !== null;
  React.useEffect(() => {
    if (!dragging) return;
    const root = document.documentElement;
    root.classList.add("leika-carrying");
    return () => root.classList.remove("leika-carrying");
  }, [dragging]);

  const layout = drag === null ? null : dragLayout(drag, items.length);

  return (
    <div className="flex w-full min-w-0 flex-col gap-1">
      {/* No gap: the entries hug like a merged row of buttons. Deaf to the
          pointer during a drag, since the rows move out from under it. */}
      <div
        ref={rowsRef}
        className={cn(
          "flex w-full min-w-0 flex-col",
          dragging && "pointer-events-none",
        )}
      >
        {items.map((item, place) => {
          const inHand = drag?.entry === place;
          const aloft = inHand || flying?.place === place;
          const offset = layout?.offsetOf(place) ?? 0;
          return (
            <div
              key={place}
              className={cn(
                "group/entry relative min-w-0",
                place > 0 && "-mt-px",
                aloft && "z-30",
              )}
              style={{
                // The entry in hand answers to the pointer without easing.
                transform: offset === 0 ? undefined : `translateY(${offset}px)`,
                transition:
                  inHand || !dragging || prefersReducedMotion()
                    ? undefined
                    : `transform ${SLIDE_MS}ms ease`,
              }}
              data-leika-list-item
              data-leika-list-carried={inHand || undefined}
            >
              {children(item, {
                place,
                id: ids.current[place],
                slot: layout?.slotOf(place) ?? place,
                aloft,
                count: items.length,
              })}
              {/* Inside the box at its end; `z-20` beats the focused box's own
                  lift, which would take their clicks. */}
              {!frozen && (
                <span
                  className={cn(
                    "absolute inset-y-0 right-1.5 z-20 flex items-center",
                    inHand ? "opacity-100" : CONTROLS,
                  )}
                  data-leika-list-controls
                >
                  <button
                    type="button"
                    className={cn(CONTROL, "cursor-grab")}
                    // "Reorder", not "Move": "Remove entry 1" contains
                    // "Move entry 1", so the names would match by substring.
                    aria-label={`Reorder entry ${place + 1}`}
                    title="Drag to reorder"
                    disabled={disabled}
                    onPointerDown={(event) => takeHold(event, place)}
                    onKeyDown={(event) => nudge(event, place)}
                    data-leika-list-grip
                  >
                    <GripVerticalIcon className="size-3.5" />
                  </button>
                  <button
                    type="button"
                    className={CONTROL}
                    aria-label={`Remove entry ${place + 1}`}
                    title="Remove"
                    disabled={disabled}
                    onClick={() =>
                      update(
                        ids.current.filter((_, other) => other !== place),
                        items.filter((_, other) => other !== place),
                      )
                    }
                    data-leika-list-remove
                  >
                    <XIcon className="size-3.5" />
                  </button>
                </span>
              )}
            </div>
          );
        })}
      </div>
      {!frozen && (
        <Button
          type="button"
          variant="outline"
          className="w-full"
          disabled={disabled}
          onClick={() =>
            update([...ids.current, minted.current++], [...items, blank()])
          }
          data-leika-button
          data-leika-button-color="default"
          data-leika-list-add
        >
          <PlusIcon data-icon="inline-start" />
          Add
        </Button>
      )}
    </div>
  );
}
