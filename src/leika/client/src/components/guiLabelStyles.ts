/** Every GUI label's type, also worn by the settings rows and a media
 * preview's title: muted and normal weight, so a panel of labels does not
 * compete with the values. */
export const guiLabelClassName =
  "text-muted-foreground font-normal leading-tight";

/** A row: a label column beside the controls, centered on the 24px row. The
 * column is 6rem, or 35% of a row too narrow to leave the controls room. */
export const guiRowGridClassName =
  "grid min-h-6 grid-cols-[minmax(0,min(6rem,35%))_minmax(0,1fr)] items-center";
