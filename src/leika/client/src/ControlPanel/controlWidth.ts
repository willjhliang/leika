/** The control panel's starting width, and how far a viewer may resize it.
 * `max-w-80` in the bottom sheet restates the starting width for Tailwind. */
export const CONTROL_WIDTH_PX = 320;
export const MIN_CONTROL_WIDTH_PX = 220;
export const MAX_CONTROL_WIDTH_PX = 600;

/** A popout as wide as the panel's rows at the starting width (20rem less
 * the panel's padding), narrowing only for a narrower viewport. */
export const POPOUT_WIDTH_CLASS = "w-[min(18.5rem,calc(100vw-1rem))]";
