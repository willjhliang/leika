import * as React from "react";

import { Button } from "@/components/ui/button";
import { Field, FieldContent, FieldLabel } from "@/components/ui/field";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { useLongPressTooltip } from "@/hooks/useLongPressTooltip";
import { cn } from "@/lib/utils";
import { HoverScrollText } from "./HoverScrollText";
import { guiLabelClassName, guiRowGridClassName } from "./guiLabelStyles";

/** The id of a row's hint, read as the description of what the row's name
 * lands on; undefined without one. */
const hintIdOf = (uuid: string, hint: string | null | undefined) =>
  hint == null ? undefined : `${uuid}-hint`;

/** What a row hands the control it names: the id its label points at, and
 * the id of the hint that describes the control. */
export type GuiControlProps = { id: string; "aria-describedby"?: string };

/** A hint's tooltip: a few lines at most, wrapped anywhere. */
const HINT_CLASS = "max-w-60 whitespace-normal [overflow-wrap:anywhere]";

/** A tooltip around `children`, or `children` alone without a hint, opened
 * by hover, keyboard focus and, on a touch screen, a long press. Kept mounted
 * while disabled, so a remount never interrupts a drag on the child. */
export function HintTooltip({
  hint,
  disabled = false,
  longPress = true,
  children,
}: {
  hint?: string | null;
  disabled?: boolean;
  /** Off where a long press is the child's own, as on a row's controls,
   * whose label takes it instead. */
  longPress?: boolean;
  children: React.ReactElement;
}) {
  const press = useLongPressTooltip();
  if (hint == null) return children;
  return (
    <Tooltip disabled={disabled} {...press.root}>
      <TooltipTrigger render={children} {...(longPress ? press.trigger : {})} />
      <TooltipContent className={HINT_CLASS}>{hint}</TooltipContent>
    </Tooltip>
  );
}

/** A row's label, ellipsized to its column. A long press on it shows a
 * touch screen what hover finds on the controls, the hint, under the whole
 * label if the column cuts it short; hover scrolls the label instead. */
function RowLabel({
  id,
  label,
  hint,
  ...props
}: React.ComponentProps<typeof FieldLabel> & {
  label: string;
  hint?: string | null;
}) {
  const [cut, setCut] = React.useState(false);
  const press = useLongPressTooltip((trigger) => {
    const clipped =
      trigger.querySelector("[data-leika-hover-scroll-overflow]") !== null;
    setCut(clipped);
    return clipped || hint != null;
  });
  return (
    <Tooltip {...press.root}>
      {/* The trigger takes the id, which it would otherwise replace. */}
      <TooltipTrigger
        id={id}
        render={<FieldLabel {...props} />}
        {...press.trigger}
      >
        {/* `text-overflow` does nothing on the flex label itself. */}
        <HoverScrollText className="w-full">{label}</HoverScrollText>
      </TooltipTrigger>
      <TooltipContent className={cn(HINT_CLASS, "flex-col items-start")}>
        {cut && <span className="font-medium">{label}</span>}
        {hint}
      </TooltipContent>
    </Tooltip>
  );
}

/** A GUI row: a fixed label column beside the controls, or without a label
 * the controls across the whole row. A label that names the control hands
 * `children` the control's id and hint (`GuiControlProps`) to put on it; one
 * that cannot names the row, which carries the hint too. */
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
  label?: string | null;
  hint?: string | null;
  hintDisabled?: boolean;
  disabled?: boolean;
  /** Put the label beside the first row of a stacked control rather than
   * centered against all of it. */
  alignLabelToFirstRow?: boolean;
} & (
  | {
      /** Whether the label names the control through `htmlFor`. Off for
       * buttons, whose own text is their name and which a `<label for>`
       * would click. */
      associateLabel?: true;
      children: (control: GuiControlProps) => React.ReactNode;
    }
  | { associateLabel: false; children: React.ReactNode }
)) {
  const hintId = hintIdOf(uuid, hint);
  const controls =
    typeof children === "function"
      ? children({ id: uuid, "aria-describedby": hintId })
      : children;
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
      <HintTooltip hint={hint} disabled={hintDisabled} longPress={false}>
        <Field {...state}>
          {controls}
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
      <RowLabel
        id={labelId}
        htmlFor={associateLabel ? uuid : undefined}
        className={cn(
          "w-full min-w-0",
          alignLabelToFirstRow && "flex min-h-6 items-center",
          guiLabelClassName,
        )}
        label={label}
        hint={hint}
      />
      <HintTooltip hint={hint} disabled={hintDisabled} longPress={false}>
        <FieldContent className="gui-row-controls min-w-0">
          {controls}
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
 * named by the label and described by the hint; without one, across the
 * whole row, since its face already says what it is, and the button, drawn
 * by `children` from the props it is handed, is described by the hint. */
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
  children: (button: GuiControlProps) => React.ReactElement;
}) {
  if (label !== null)
    return (
      <GuiInputRow {...{ uuid, hint, label, disabled }} associateLabel={false}>
        {children({ id: uuid })}
      </GuiInputRow>
    );
  const hintId = hintIdOf(uuid, hint);
  const button = children({ id: uuid, "aria-describedby": hintId });
  if (hint === null) return button;
  return (
    <HintTooltip hint={hint}>
      <span className="block w-full">
        {button}
        <span id={hintId} className="sr-only">
          {hint}
        </span>
      </span>
    </HintTooltip>
  );
}
