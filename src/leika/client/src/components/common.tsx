import * as React from "react";

import { Button } from "@/components/ui/button";
import { Field, FieldContent, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { HoverScrollText } from "./HoverScrollText";
import { guiLabelClassName, guiRowGridClassName } from "./guiLabelStyles";
import { hintIdOf } from "./hintId";
import { finiteNumberOrNull, significant } from "./numberInputUtils";

/** A tooltip around `children`, or `children` alone without a hint. Kept
 * mounted while disabled, so a remount never interrupts a drag on the child. */
export function HintTooltip({
  hint,
  disabled = false,
  children,
}: {
  hint?: string | null;
  disabled?: boolean;
  children: React.ReactElement;
}) {
  if (hint == null) return children;
  return (
    <Tooltip disabled={disabled}>
      <TooltipTrigger render={children} />
      <TooltipContent className="max-w-60 whitespace-normal [overflow-wrap:anywhere]">
        {hint}
      </TooltipContent>
    </Tooltip>
  );
}

/** A GUI row: a fixed label column beside the controls, or without a label
 * the controls across the whole row. A label that names the control leaves
 * it to the control to name the hint in `aria-describedby`; one that cannot,
 * names the row, which carries the hint too. */
export function GuiInputRow({
  uuid,
  label,
  hint,
  hintDisabled,
  disabled = false,
  associateLabel = true,
  alignLabelToFirstRow = false,
  children,
}: {
  uuid: string;
  children: React.ReactNode;
  label?: string | null;
  hint?: string | null;
  hintDisabled?: boolean;
  disabled?: boolean;
  /** Whether the label names the control through `htmlFor`. Off for buttons,
   * whose own text is their name and which a `<label for>` would click. */
  associateLabel?: boolean;
  /** Put the label beside the first row of a stacked control rather than
   * centered against all of it. */
  alignLabelToFirstRow?: boolean;
}) {
  const hintId = hintIdOf(uuid, hint);
  const labelId = `${uuid}-label`;
  const state = {
    "data-disabled": disabled || undefined,
    ...(!associateLabel && {
      "aria-labelledby": label == null ? undefined : labelId,
      "aria-describedby": hintId,
    }),
  };
  const description = hintId && (
    <span id={hintId} className="sr-only">
      {hint}
    </span>
  );
  if (label == null)
    return (
      <HintTooltip hint={hint} disabled={hintDisabled}>
        <Field {...state}>
          {children}
          {description}
        </Field>
      </HintTooltip>
    );
  return (
    <Field
      orientation="horizontal"
      // Field's horizontal variant top-aligns a row holding a FieldContent.
      className={cn(
        guiRowGridClassName,
        "has-[>[data-slot=field-content]]:items-center",
        alignLabelToFirstRow &&
          "items-start has-[>[data-slot=field-content]]:items-start",
      )}
      {...state}
      data-leika-gui-row
    >
      <FieldLabel
        id={labelId}
        htmlFor={associateLabel ? uuid : undefined}
        className={cn(
          "w-full min-w-0",
          alignLabelToFirstRow && "flex min-h-6 items-center",
          guiLabelClassName,
        )}
      >
        {/* `text-overflow` does nothing on the flex label itself. */}
        <HoverScrollText className="w-full">{label}</HoverScrollText>
      </FieldLabel>
      <HintTooltip hint={hint} disabled={hintDisabled}>
        <FieldContent className="gui-row-controls min-w-0">
          {children}
        </FieldContent>
      </HintTooltip>
      {description}
    </Field>
  );
}

/** A button in one of Python's colorways: Leika's "default" is shadcn's
 * outlined button, and "inverse" shadcn's filled `default`. */
export function GuiButton({
  color = "default",
  onKeyDown,
  ...props
}: Omit<React.ComponentProps<typeof Button>, "variant" | "color"> & {
  color?: "default" | "inverse";
}) {
  return (
    <Button
      variant={color === "inverse" ? "default" : "outline"}
      data-leika-button
      data-leika-button-color={color}
      // A held Enter repeats its keydown, and each repeat would press again.
      onKeyDown={(event) => {
        if (event.key === "Enter" && event.repeat) event.preventDefault();
        onKeyDown?.(event);
      }}
      {...props}
    />
  );
}

/** Server-rendered icon markup, sized to sit inline before a control's text,
 * which names the control. */
export function IconHtml({ html }: { html: string }) {
  return (
    <span
      aria-hidden
      data-icon="inline-start"
      className="size-3.5 [&_svg]:size-full"
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}

/** A button-shaped control: with a label, in a row's control column, the row
 * named by the label; without one, across the whole row, since its face
 * already says what it is, and the button names the hint (`hintIdOf`). */
export function GuiButtonRow({
  uuid,
  label,
  hint,
  disabled = false,
  children,
}: {
  uuid: string;
  label: string | null;
  hint: string | null;
  disabled?: boolean;
  children: React.ReactElement;
}) {
  if (label !== null)
    return (
      <GuiInputRow {...{ uuid, hint, label, disabled }} associateLabel={false}>
        {children}
      </GuiInputRow>
    );
  if (hint === null) return children;
  return (
    <HintTooltip hint={hint}>
      <span className="block w-full">
        {children}
        <span id={hintIdOf(uuid, hint)} className="sr-only">
          {hint}
        </span>
      </span>
    </HintTooltip>
  );
}

/** A number field that keeps partial text such as "-" or "1e" as a draft,
 * and commits a finite number as typed while it lies within `min` and `max`.
 * Outside them it stays a draft marked invalid, until leaving the field shows
 * the value again. Values show 15 significant digits. */
export function NumericInput({
  value,
  onValueChange,
  min,
  max,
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
  const shown = String(significant(value));
  const [draft, setDraft] = React.useState(shown);
  // A new value replaces the draft unless the draft already reads as it, as
  // one being typed does; set while rendering, so a value commits once.
  const [previous, setPrevious] = React.useState(value);
  if (!Object.is(previous, value)) {
    setPrevious(value);
    if (!Object.is(finiteNumberOrNull(draft), value)) setDraft(shown);
  }
  const inRange = (number: number) =>
    number >= (min ?? -Infinity) && number <= (max ?? Infinity);
  const typed = finiteNumberOrNull(draft);

  return (
    <Input
      {...props}
      type="number"
      min={min}
      max={max}
      value={draft}
      aria-invalid={(typed !== null && !inRange(typed)) || undefined}
      onChange={(event) => {
        setDraft(event.currentTarget.value);
        const parsed = finiteNumberOrNull(event.currentTarget.value);
        if (parsed !== null && inRange(parsed)) onValueChange(parsed);
      }}
      // The wheel steps a focused number field; blurred, it scrolls the panel.
      onWheel={(event) => event.currentTarget.blur()}
      onBlur={(event) => {
        setDraft(shown);
        onBlur?.(event);
      }}
    />
  );
}
