/** The shell's pills and round buttons, in the panel header and on panes:
 * bare until hovered or while their popup is open, then a round tint,
 * `--leika-header-control` tall. */
export const HEADER_CONTROL_CLASS =
  "h-(--leika-header-control) rounded-full border-0 bg-transparent text-muted-foreground hover:bg-(--leika-tint) hover:text-foreground data-popup-open:bg-(--leika-tint) data-popup-open:text-foreground";

/** The same controls raised on the card's surface, so they read over pane
 * content: a pane's title and zoom button, and the button that brings back
 * a collapsed docked panel. */
export const RAISED_CONTROL_CLASS =
  "pointer-events-auto bg-card shadow-(--leika-shadow-raised) outline-none hover:bg-[color-mix(in_oklab,var(--card),var(--foreground)_6%)] focus-visible:ring-2 focus-visible:ring-ring/50";
