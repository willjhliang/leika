/** Keys that act rather than move focus. Focus that moves after one is a
 * closing popup or dialog handing it back to its trigger, or an action
 * placing it: not the reader moving through the page, so it opens no hint
 * (which would cover what the key just showed and take the next Escape) and
 * holds no peeking panel. */
const ACTING_KEYS = new Set(["Escape", "Enter", " "]);
/** The latest key pressed since the latest pointer press, if any. */
let lastKey: string | null = null;

/** Note the page's latest key, until `signal` aborts. */
export function noteKeys(signal: AbortSignal) {
  const options = { capture: true, signal };
  window.addEventListener(
    "keydown",
    (event) => {
      lastKey = event.key;
    },
    options,
  );
  window.addEventListener(
    "pointerdown",
    () => {
      lastKey = null;
    },
    options,
  );
}

/** Whether focus that just landed on `element` is the keyboard's: focus a
 * key moved there, which `:focus-visible` shows, unless the key acted. A
 * pointer press moves none, though Chrome counts a click into a text field
 * as visible focus. */
export function keyboardMovedFocus(element: Element) {
  return (
    lastKey !== null &&
    !ACTING_KEYS.has(lastKey) &&
    element.matches(":focus-visible")
  );
}
