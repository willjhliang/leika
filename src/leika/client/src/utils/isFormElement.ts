/** Whether the target is a text-entry control, where global shortcuts must
 * not fire. */
export function isFormElement(target: EventTarget | Element | null): boolean {
  const el = target as HTMLElement | null;
  if (el === null) return false;
  const tag = el.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") {
    return true;
  }
  return el.isContentEditable;
}
