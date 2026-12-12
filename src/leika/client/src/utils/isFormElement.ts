/** Input types that take no typed text: a key reaches one only to press,
 * check, pick or step it. */
const UNTYPED_INPUTS = new Set([
  "button",
  "checkbox",
  "color",
  "file",
  "image",
  "radio",
  "range",
  "reset",
  "submit",
]);

/** Whether the target takes typed text, where global shortcuts must not
 * fire: a text field, a native select's type-ahead or editable content. A
 * slider, checkbox or button does not, so shortcuts still work after one is
 * used. */
export function isFormElement(target: EventTarget | null): boolean {
  const element = target as HTMLElement | null;
  switch (element?.tagName) {
    case "INPUT":
      return !UNTYPED_INPUTS.has((element as HTMLInputElement).type);
    case "TEXTAREA":
    case "SELECT":
      return true;
    default:
      return element?.isContentEditable === true;
  }
}
