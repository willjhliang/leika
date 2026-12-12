/** How menus, popovers, dialogs and toasts look: as the floating panel does,
 * with its corners and its floating shadow, whose hairline outlines them,
 * in either style. What sits close inside one rounds to the panel's radius
 * less its inset, so the corners stay concentric. Tooltips keep their own. */
export const FLOATING_SURFACE =
  "rounded-(--leika-panel-radius) shadow-(--leika-shadow-floating)";

/** How popups and dialogs open and close: they fade and grow from 95%, a
 * floating popup sliding in from the side it opens on; under reduced motion
 * they only fade. Transitions on Base UI's starting and ending styles, not
 * keyframes, so a popup closed mid-entrance turns back from where it is. */
export const POPUP_MOTION =
  "transition-[opacity,scale,translate] duration-100 ease-out data-starting-style:opacity-0 data-ending-style:opacity-0 motion-safe:data-starting-style:scale-95 motion-safe:data-ending-style:scale-95 motion-safe:data-[side=bottom]:data-starting-style:-translate-y-2 motion-safe:data-[side=top]:data-starting-style:translate-y-2 motion-safe:data-[side=left]:data-starting-style:translate-x-2 motion-safe:data-[side=right]:data-starting-style:-translate-x-2 motion-safe:data-[side=inline-start]:data-starting-style:translate-x-2 motion-safe:data-[side=inline-end]:data-starting-style:-translate-x-2";
