import * as React from "react";

import { Input } from "@/components/ui/input";
import { useTextFit } from "../hooks/useTextFit";
import { finiteNumberOrNull, formatNumber } from "./numberInputUtils";

/** How long typing pauses before a number field commits what it reads. */
const NUMBER_TYPING_PAUSE_MS = 500;

/** A number field that keeps partial text such as "-" or "1e" as a draft.
 * Typed text commits once typing pauses, on Enter or on leaving the field,
 * and only while it reads as a finite number within `min` and `max`, so the
 * 1 on the way to 15 is never sent; the arrow keys commit each step at once.
 * Out of range, the draft is marked invalid until leaving the field shows the
 * value again. Focused, the field shows the whole value, otherwise as many
 * of its digits as fit (`formatNumber`). */
export function NumericInput({
  value,
  onValueChange,
  min,
  max,
  onKeyDown,
  onFocus,
  onBlur,
  ...props
}: Omit<
  React.ComponentProps<typeof Input>,
  "value" | "onChange" | "type" | "min" | "max"
> & {
  value: number;
  onValueChange: (value: number) => void;
  min?: number;
  max?: number;
}) {
  const whole = formatNumber(value);
  const [draft, setDraft] = React.useState(whole);
  // A new value replaces the draft unless the draft already reads as it, as
  // one being typed does; set while rendering, so a value commits once.
  const [previous, setPrevious] = React.useState(value);
  if (!Object.is(previous, value)) {
    setPrevious(value);
    if (!Object.is(finiteNumberOrNull(draft), value)) setDraft(whole);
  }
  const [focused, setFocused] = React.useState(false);
  const { ref, fits } = useTextFit<HTMLInputElement>();
  const fitted = React.useMemo(
    () => formatNumber(value, 15, fits),
    [value, fits],
  );
  const inRange = (number: number) =>
    number >= (min ?? -Infinity) && number <= (max ?? Infinity);
  const typed = finiteNumberOrNull(draft);

  // The typing awaiting its pause, committed through the latest callback.
  const pending = React.useRef<ReturnType<typeof setTimeout>>(undefined);
  const change = React.useRef(onValueChange);
  change.current = onValueChange;
  React.useEffect(() => () => clearTimeout(pending.current), []);
  const commit = (text: string) => {
    clearTimeout(pending.current);
    pending.current = undefined;
    const number = finiteNumberOrNull(text);
    if (number !== null && inRange(number)) change.current(number);
  };
  const stepping = React.useRef(false);

  return (
    <Input
      {...props}
      ref={ref}
      type="number"
      min={min}
      max={max}
      value={focused ? draft : fitted}
      aria-invalid={(typed !== null && !inRange(typed)) || undefined}
      onKeyDown={(event) => {
        stepping.current = event.key === "ArrowUp" || event.key === "ArrowDown";
        if (event.key === "Enter" && pending.current !== undefined)
          commit(event.currentTarget.value);
        onKeyDown?.(event);
      }}
      onChange={(event) => {
        const field = event.currentTarget;
        const text = field.value;
        setDraft(text);
        clearTimeout(pending.current);
        if (stepping.current) commit(text);
        else
          pending.current = setTimeout(
            // Nothing, if a new value has replaced the text meanwhile.
            () => commit(field.value === text ? text : ""),
            NUMBER_TYPING_PAUSE_MS,
          );
      }}
      // The wheel steps a focused number field; blurred, it scrolls the panel.
      onWheel={(event) => event.currentTarget.blur()}
      onFocus={(event) => {
        setFocused(true);
        onFocus?.(event);
      }}
      onBlur={(event) => {
        if (pending.current !== undefined) commit(event.currentTarget.value);
        setDraft(whole);
        setFocused(false);
        onBlur?.(event);
      }}
    />
  );
}
