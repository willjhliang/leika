/** The keyboard focus ring the controls wear (`focus-ring`), on the shell's
 * controls and on the panel header's own surface, which is a button from
 * the keyboard. */
export const SHELL_FOCUS_RING = "outline-none focus-visible:focus-ring";

/** The shell's pills and round buttons, in the panel header and on panes:
 * bare until hovered or while their popup is open, then a round tint,
 * `--leika-header-control` tall. Borderless, so the ring marks focus. A
 * popup is a menu or popout the control expands, not its tooltip. */
export const HEADER_CONTROL_CLASS = `h-(--leika-header-control) rounded-full border-0 bg-transparent text-muted-foreground hover:bg-(--leika-tint) hover:text-foreground aria-expanded:aria-[haspopup]:bg-(--leika-tint) aria-expanded:aria-[haspopup]:text-foreground ${SHELL_FOCUS_RING}`;

/** The card's surface, raised so it reads over pane content: a lone video's
 * bar, which tints only the button under the pointer. */
export const RAISED_SURFACE_CLASS =
  "pointer-events-auto bg-card shadow-(--leika-shadow-raised)";

/** Header controls on the raised surface, tinted while hovered: a pane's
 * title and zoom button, and the button that brings back a collapsed docked
 * panel. */
export const RAISED_CONTROL_CLASS = `${RAISED_SURFACE_CLASS} hover:bg-[color-mix(in_oklab,var(--card),var(--foreground)_6%)]`;
