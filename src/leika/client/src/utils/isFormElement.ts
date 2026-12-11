/** Whether the target is a text-entry control, where global shortcuts must
 * not fire. */
export function isFormElement(target: EventTarget | null): boolean {
  const element = target as HTMLElement | null;
  return (
    ["INPUT", "TEXTAREA", "SELECT"].includes(element?.tagName ?? "") ||
    element?.isContentEditable === true
  );
}
