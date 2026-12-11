import * as React from "react";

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
import { finiteNumberOrNull } from "./numberInputUtils";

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
      <TooltipContent className="max-w-60 whitespace-normal">
        {hint}
      </TooltipContent>
    </Tooltip>
  );
}

/** A GUI row: a fixed label column beside the controls, or without a label
 * the controls across the whole row. */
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
   * centred against all of it. */
  alignLabelToFirstRow?: boolean;
}) {
  const state = { "data-disabled": disabled || undefined };
  if (label == null)
    return (
      <HintTooltip hint={hint} disabled={hintDisabled}>
        <Field {...state}>{children}</Field>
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
        htmlFor={associateLabel ? uuid : undefined}
        className={cn(
          "w-full min-w-0",
          alignLabelToFirstRow && "flex min-h-6 items-center",
          guiLabelClassName,
        )}
        title={label}
      >
        {/* `text-overflow` does nothing on the flex label itself. */}
        <HoverScrollText className="w-full">{label}</HoverScrollText>
      </FieldLabel>
      <HintTooltip hint={hint} disabled={hintDisabled}>
        <FieldContent className="gui-row-controls min-w-0">
          {children}
        </FieldContent>
      </HintTooltip>
    </Field>
  );
}

/** Server-rendered icon markup, sized to sit inline before a control's text. */
export function IconHtml({ html }: { html: string }) {
  return (
    <span
      data-icon="inline-start"
      className="size-3.5 [&_svg]:size-full"
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}

/** A button-shaped control: with a label, in a row's control column; without
 * one, across the whole row, since its face already says what it is. */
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
      <span className="block w-full">{children}</span>
    </HintTooltip>
  );
}

/** A number field that keeps partial text such as "-" or "1e" as a draft and
 * commits only finite numbers, rounded to `precision`. */
export function NumericInput({
  value,
  onValueChange,
  precision,
  onBlur,
  ...props
}: Omit<React.ComponentProps<typeof Input>, "value" | "onChange" | "type"> & {
  value: number;
  onValueChange: (value: number) => void;
  precision?: number;
}) {
  const [draft, setDraft] = React.useState(() => String(value));
  // A new value replaces the draft unless the draft already reads as it.
  React.useEffect(() => {
    setDraft((current) =>
      Object.is(finiteNumberOrNull(current), value) ? current : String(value),
    );
  }, [value]);

  return (
    <Input
      {...props}
      type="number"
      value={draft}
      onChange={(event) => {
        setDraft(event.currentTarget.value);
        const parsed = finiteNumberOrNull(event.currentTarget.value);
        if (parsed === null) return;
        onValueChange(
          precision === undefined
            ? parsed
            : Number(parsed.toFixed(Math.max(0, precision))),
        );
      }}
      onBlur={(event) => {
        setDraft(String(value));
        onBlur?.(event);
      }}
    />
  );
}
