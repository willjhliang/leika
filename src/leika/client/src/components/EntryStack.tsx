import { GripVerticalIcon, PlusIcon, XIcon } from "lucide-react";
import * as React from "react";
import { flushSync } from "react-dom";

import { cn } from "@/lib/utils";
import { prefersReducedMotion } from "../utils/motion";
import { GuiButton, HintTooltip } from "./common";
import {
  dragLayout,
  holdEntry,
  moveEntry,
  type EntryDrag,
} from "./entryStackDrag";

/** How long a row takes to travel, stepping aside or landing, on Leika's one
 * curve. */
const SLIDE_MS = 150;
const SLIDE_EASING = "var(--ease-out)";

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
  /** Made by Add: its field takes the keyboard as it mounts. */
  added: boolean;
  count: number;
};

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
  const added = React.useRef<number | null>(null);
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
  const slideIn = (place: number, from: number) => {
    const row = rows()[place];
    return from === 0 || prefersReducedMotion() || row === undefined
      ? undefined
      : row.animate(
          [{ transform: `translateY(${from}px)` }, { transform: "none" }],
          // An animation's easing takes no `var()`: it is read off the row.
          {
            duration: SLIDE_MS,
            easing: getComputedStyle(row).getPropertyValue("--ease-out"),
          },
        );
  };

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
      // Each move renders before the frame paints, so the entry keeps up
      // with the pointer instead of trailing it by a frame.
      (next) =>
        next === null ? setDrag(null) : flushSync(() => setDrag(next)),
      (dropped, released) => {
        abortDrag.current = null;
        const { landing, lift } = dragLayout(dropped, items.length);
        const place = released ? landing : entry;
        if (place !== entry) reorder(entry, place);
        land(place, lift - (place - entry) * stride, false);
      },
    );
  };

  /** The same move from the keyboard, made at once: a key repeats faster
   * than a slide would land. */
  const nudge = (event: React.KeyboardEvent, place: number) => {
    const step =
      event.key === "ArrowUp" ? -1 : event.key === "ArrowDown" ? 1 : 0;
    const to = place + step;
    if (step === 0 || to < 0 || to >= items.length) return;
    event.preventDefault();
    reorder(place, to);
    land(to, 0, true);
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

  // The rows' grip and remove handlers, the same functions on every render so
  // that a change to one entry renders its row alone, calling this render's.
  const latestActions = React.useRef<RowActions>(null!);
  React.useLayoutEffect(() => {
    latestActions.current = {
      takeHold,
      nudge,
      remove: (place) =>
        update(
          ids.current.filter((_, other) => other !== place),
          items.filter((_, other) => other !== place),
        ),
    };
  });
  const [actions] = React.useState<RowActions>(() => ({
    takeHold: (...args) => latestActions.current.takeHold(...args),
    nudge: (...args) => latestActions.current.nudge(...args),
    remove: (...args) => latestActions.current.remove(...args),
  }));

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
          return (
            <StackRow
              key={place}
              item={item}
              place={place}
              id={ids.current[place]}
              slot={layout?.slotOf(place) ?? place}
              aloft={inHand || flying?.place === place}
              added={ids.current[place] === added.current}
              count={items.length}
              inHand={inHand}
              offset={layout?.offsetOf(place) ?? 0}
              dragging={dragging}
              disabled={disabled}
              frozen={frozen}
              actions={actions}
              render={children}
            />
          );
        })}
      </div>
      {!frozen && (
        <GuiButton
          type="button"
          className="w-full"
          disabled={disabled}
          onClick={() => {
            added.current = minted.current++;
            update([...ids.current, added.current], [...items, blank()]);
          }}
          data-leika-list-add
        >
          <PlusIcon data-icon="inline-start" />
          Add
        </GuiButton>
      )}
    </div>
  );
}

/** What a row's grip and remove do, by the row's place. */
interface RowActions {
  takeHold: (
    event: React.PointerEvent<HTMLButtonElement>,
    place: number,
  ) => void;
  nudge: (event: React.KeyboardEvent, place: number) => void;
  remove: (place: number) => void;
}

type StackRowProps<T> = EntryRow & {
  item: T;
  inHand: boolean;
  offset: number;
  dragging: boolean;
  disabled: boolean;
  frozen: boolean;
  actions: RowActions;
  render: (item: T, row: EntryRow) => React.ReactNode;
};

/** Whether two entries read the same: an array entry, such as a list's
 * words and mark, by its parts, which a new list value makes anew. */
const sameEntry = (a: unknown, b: unknown) =>
  Object.is(a, b) ||
  (Array.isArray(a) &&
    Array.isArray(b) &&
    a.length === b.length &&
    a.every((part, index) => Object.is(part, b[index])));

/** One entry's row with its grip and remove. Memoized, entries compared by
 * their parts, so a change to one entry, or to the list's value from the
 * server, renders only the rows it changes: each row holds a field, a mark
 * and two tooltips, and a long list re-rendered whole is slow. */
const StackRow = React.memo(
  function StackRow<T>({
    item,
    place,
    id,
    slot,
    aloft,
    added,
    count,
    inHand,
    offset,
    dragging,
    disabled,
    frozen,
    actions,
    render,
  }: StackRowProps<T>) {
    return (
      <div
        // The row reveals its grip and remove, which stay mounted for the tab
        // order and the focus a reorder hands on.
        data-leika-reveal-region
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
              : `transform ${SLIDE_MS}ms ${SLIDE_EASING}`,
        }}
        data-leika-list-item
        data-leika-list-carried={inHand || undefined}
      >
        {render(item, { place, id, slot, aloft, added, count })}
        {/* Inside the box at its end; `z-20` beats the focused box's own
            lift, which would take their clicks. Parted for a finger. */}
        {!frozen && (
          <span
            className={cn(
              "absolute inset-y-0 right-1.5 z-20 flex items-center pointer-coarse:gap-1",
              !inHand && "reveal-overlay",
            )}
            data-leika-list-controls
          >
            <HintTooltip hint="Drag to reorder">
              <button
                type="button"
                // `touch-none`: a finger drags the entry, not the page.
                className={cn(CONTROL, "cursor-grab touch-none")}
                // "Reorder", not "Move": "Remove entry 1" contains
                // "Move entry 1", so the names would match by substring.
                aria-label={`Reorder entry ${place + 1}`}
                disabled={disabled}
                onPointerDown={(event) => actions.takeHold(event, place)}
                onKeyDown={(event) => actions.nudge(event, place)}
                data-leika-list-grip
              >
                <GripVerticalIcon className="size-3.5" />
              </button>
            </HintTooltip>
            <HintTooltip hint="Remove">
              <button
                type="button"
                className={CONTROL}
                aria-label={`Remove entry ${place + 1}`}
                disabled={disabled}
                onClick={() => actions.remove(place)}
                data-leika-list-remove
              >
                <XIcon className="size-3.5" />
              </button>
            </HintTooltip>
          </span>
        )}
      </div>
    );
  },
  (before, after) =>
    sameEntry(before.item, after.item) &&
    (Object.keys(after) as (keyof typeof after)[]).every(
      (key) => key === "item" || Object.is(before[key], after[key]),
    ),
) as <T>(props: StackRowProps<T>) => React.ReactElement;
