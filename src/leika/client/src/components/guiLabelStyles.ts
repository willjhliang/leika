/** Every GUI label's type, also worn by the settings rows and a media
 * preview's title: muted and normal weight, so a panel of labels does not
 * compete with the values. */
export const guiLabelClassName =
  "text-muted-foreground font-normal leading-tight";

/** A stack of rows, 8px apart: a container's, a form popout's, the settings
 * and the connection popouts'. It is the container its rows size their
 * label column from (`guiRowGridClassName`). */
export const guiRowStackClassName =
  "@container flex w-full min-w-0 flex-col gap-2";

/** A row: a label column beside the controls, 8px apart, centered on the
 * 24px row. The column is 6rem, or 35% of a stack too narrow to leave the
 * controls room. It is a share of the stack's width, not the row's, so a row
 * narrower than the stack, as a mini form's beside its send button, starts
 * its controls where the others do. */
export const guiRowGridClassName =
  "grid min-h-6 grid-cols-[minmax(0,min(6rem,35cqi))_minmax(0,1fr)] items-center gap-2";
