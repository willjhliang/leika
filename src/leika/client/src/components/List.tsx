import * as React from "react";
import type { ReactNode } from "react";

import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import {
  NativeRadioGroupItem,
  RadioGroup,
  RadioGroupItem,
} from "@/components/ui/radio-group";
import { cn } from "@/lib/utils";
import { useGuiComponent } from "../ControlPanel/GuiComponentContext";
import { GuiListMessage } from "../WebsocketMessages";
import { GuiInputRow } from "./common";
import { EntryStack, type EntryRow } from "./EntryStack";
import { HoverScrollText } from "./HoverScrollText";

/** One row: what it says, and whether it is marked. */
type Row = [string, boolean];

/** An editable list of text rows, each optionally with a mark. Every change --
 * typing, marking, adding, removing, moving -- reports the whole list, and a
 * mark travels with its words. Frozen, rows cannot be added, removed or moved;
 * a frozen marked list becomes one to work through, its words drawn as labels
 * that mark the row. */
export default function ListComponent({
  uuid,
  value,
  props: { label, hint, disabled, frozen, mark },
}: GuiListMessage) {
  const { setValue } = useGuiComponent();
  // Rows are pairs whatever the mark; an unmarked list reports only its words.
  const rows: Row[] =
    mark === null
      ? (value as string[]).map((text): Row => [text, false])
      : (value as Row[]);
  // The rows the handlers edit. They and the stack's row drawing keep their
  // identity across new values, so a change renders only the rows it changes.
  const latestRows = React.useRef(rows);
  React.useLayoutEffect(() => {
    latestRows.current = rows;
  });
  const { commit, setMark, markOf, drawEntry } = React.useMemo(() => {
    const commit = (next: Row[]) =>
      setValue(uuid, mark === null ? next.map(([text]) => text) : next);
    const rewrite = (place: number, text: string) =>
      commit(
        latestRows.current.map((row, at): Row =>
          at === place ? [text, row[1]] : row,
        ),
      );
    /** Mark or unmark one row; a radio clears the rest. */
    const setMark = (place: number, marked: boolean) =>
      commit(
        latestRows.current.map(([text, was], at): Row => [
          text,
          at === place ? marked : mark !== "radio" && was,
        ]),
      );
    /** A row's mark, reaching past its 16px to fill the 24px row. A frozen
     * radio list's rows are one Base UI radio group; editable rows use native
     * same-name radios, which keep the platform's group semantics without
     * taking the arrow keys from the text fields beside them. */
    const markOf = (place: number, [text, marked]: Row) => {
      if (mark === null) return null;
      const shared = {
        id: `${uuid}-${place}`,
        disabled,
        "aria-label": text || `Option ${place + 1}`,
        className: "after:-inset-1",
        "data-leika-list-mark": true,
      };
      if (mark === "check")
        return (
          <Checkbox
            {...shared}
            checked={marked}
            onCheckedChange={(checked) => setMark(place, checked)}
          />
        );
      const radio = { ...shared, value: String(place) };
      if (frozen) return <RadioGroupItem {...radio} />;
      return (
        <NativeRadioGroupItem
          {...radio}
          name={`leika-list-${uuid}`}
          checked={marked}
          onChange={(event) => {
            if (event.currentTarget.checked) setMark(place, true);
          }}
        />
      );
    };
    /** An editable row: its field, and its mark inside the field. */
    const drawEntry = (
      row: Row,
      { place, id, slot, aloft, added, count }: EntryRow,
    ) => (
      <>
        <Input
          value={row[0]}
          autoFocus={added}
          // A right-to-left entry lays out, and is cut short, from its start.
          dir="auto"
          aria-label={`${label ?? "List"} entry ${place + 1}`}
          className={cn(
            // Focused, the box draws its ring over its neighbors.
            "relative h-6 w-full text-ellipsis focus-visible:z-10",
            // Aloft it is a box of its own, its field laid on the panel's
            // surface at once, so it hides what it passes over (an eased
            // fill is see-through for most of a drag); otherwise it
            // squares the ends it shares with the rows it is drawn
            // between.
            aloft
              ? "bg-(--leika-panel-surface) bg-linear-to-r from-(--leika-field) to-(--leika-field) pr-10 transition-none pointer-coarse:pr-11"
              : cn(
                  slot > 0 && "rounded-t-none",
                  slot < count - 1 && "rounded-b-none",
                ),
            // Room for the grip and remove while they are out (parted,
            // so wider, for a finger), and the ring drawn, and lifted
            // over the row below, while the keys are on one of them.
            !frozen && [
              "revealed:pr-10 pointer-coarse:revealed:pr-11",
              "group-has-[[data-leika-list-controls]_:focus-visible]/entry:focus-ring",
              "group-has-[[data-leika-list-controls]_:focus-visible]/entry:z-10",
            ],
            // Clears the mark, with the panel's own gap after it.
            mark !== null && "pl-7",
          )}
          disabled={disabled}
          onChange={(event) => rewrite(place, event.currentTarget.value)}
          data-leika-list-entry
        />
        {mark !== null && (
          // 4px from the border on every side of the 24px field; `z-20`
          // beats the focused field's lift, which would take its clicks.
          // Keyed by entry: rows are rewritten in place, and a reused mark
          // would ease from the previous entry's answer to this one's.
          <span
            key={id}
            className="absolute inset-y-0 left-1 z-20 flex items-center"
          >
            {markOf(place, row)}
          </span>
        )}
      </>
    );
    return { commit, setMark, markOf, drawEntry };
  }, [setValue, uuid, label, mark, disabled, frozen]);

  let list: ReactNode;
  if (frozen && mark !== null) {
    const items = rows.map((row, place) => (
      <div
        key={place}
        // At the stack's pitch, with `pl-1` where an editable row's mark sits
        // inside its field, so the two kinds line up.
        className={cn(
          "flex min-h-6 w-full min-w-0 items-center gap-2 pl-1",
          place > 0 && "-mt-px",
        )}
        data-leika-list-item
      >
        {markOf(place, row)}
        {/* The words mark the row too, a larger target than the mark. */}
        <label
          htmlFor={`${uuid}-${place}`}
          className={cn(
            "min-w-0 flex-1 text-sm",
            disabled ? "opacity-50" : "cursor-pointer",
          )}
          data-leika-list-entry
        >
          <HoverScrollText>{row[0]}</HoverScrollText>
        </label>
      </div>
    ));
    const selected = rows.findIndex(([, marked]) => marked);
    list =
      mark === "check" ? (
        <div className="flex w-full min-w-0 flex-col">{items}</div>
      ) : (
        <RadioGroup
          value={selected < 0 ? "" : String(selected)}
          onValueChange={(next) => setMark(Number(next), true)}
          disabled={disabled}
          // A labeled row names itself.
          aria-label={label === null ? "Radio list" : undefined}
          className="flex w-full min-w-0 flex-col gap-0"
        >
          {items}
        </RadioGroup>
      );
  } else {
    list = (
      <EntryStack
        items={rows}
        commit={commit}
        blank={(): Row => ["", false]}
        disabled={disabled}
        frozen={frozen}
      >
        {drawEntry}
      </EntryStack>
    );
  }

  return (
    <GuiInputRow
      {...{ uuid, hint, label, disabled }}
      associateLabel={false}
      alignLabelToFirstRow
    >
      {mark === "radio" && !frozen ? (
        <fieldset className="m-0 block w-full min-w-0 border-0 p-0">
          {label === null && <legend className="sr-only">Radio list</legend>}
          {list}
        </fieldset>
      ) : (
        list
      )}
    </GuiInputRow>
  );
}
