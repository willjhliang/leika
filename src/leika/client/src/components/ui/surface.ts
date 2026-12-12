/** The controls' materials, after the shell's: the tokens in `index.css`,
 * each spelled out once here for the primitives to share. Edges are borders,
 * inside the control's box, and shadows and the focus ring take no room, so
 * no material changes a control's size. */

/** A field, which the viewer types into or picks from: text and number
 * boxes, select and combobox triggers, a color's row. The fill sits inside
 * the edge, which is opaque on its surface (`field-edge`), so joined fields,
 * which overlap by a pixel, share one edge no darker than the rest. */
export const FIELD_SURFACE =
  "field-edge border bg-(--leika-field) bg-clip-padding hover:field-edge-hover aria-invalid:border-destructive";

/** A button: raised just above its surface, as the shell's pills are on a
 * pane. Its edge is a field's, a border inside its box, so a column of
 * buttons and fields keeps one edge, and it lifts on a soft shadow. */
export const RAISED_SURFACE =
  "field-edge bg-(--leika-raised) shadow-(--leika-shadow-lift)";

/** A raised control under the pointer or with its popup open. */
export const RAISED_HOVER =
  "hover:bg-[color-mix(in_oklab,var(--leika-raised),var(--foreground)_5%)] aria-expanded:bg-[color-mix(in_oklab,var(--leika-raised),var(--foreground)_5%)]";

/** A segmented control's track: a well its segments sit in, inset 2px, so
 * each segment rounds concentrically inside it. */
export const SEGMENT_TRACK = "rounded-lg bg-(--leika-well) p-0.5";
export const SEGMENT = "rounded-[calc(var(--radius)-2px)]";

/** A segment or tab that is not selected: its label quieter than the
 * selected one's, 4.5:1 or more on the well, and tinted under the pointer,
 * so only selection takes the foreground. */
export const SEGMENT_LABEL = "text-foreground/70 hover:bg-(--leika-tint)";

/** Keyboard focus: the one ring (`focus-ring` in `index.css`). */
export const FOCUS_RING = "outline-none focus-visible:focus-ring";
