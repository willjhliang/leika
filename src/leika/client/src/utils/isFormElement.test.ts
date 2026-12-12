import { describe, expect, it } from "vitest";

import { isFormElement } from "./isFormElement";

const element = (tagName: string, extra: Record<string, unknown> = {}) =>
  ({ tagName, isContentEditable: false, ...extra }) as unknown as EventTarget;

describe("isFormElement", () => {
  it.each([
    element("INPUT", { type: "text" }),
    element("INPUT", { type: "number" }),
    element("INPUT", { type: "search" }),
    element("TEXTAREA"),
    element("SELECT"),
    element("DIV", { isContentEditable: true }),
  ])("counts %o, which takes typed text", (target) => {
    expect(isFormElement(target)).toBe(true);
  });

  it.each([
    element("INPUT", { type: "range" }),
    element("INPUT", { type: "checkbox" }),
    element("INPUT", { type: "radio" }),
    element("INPUT", { type: "color" }),
    element("INPUT", { type: "file" }),
    element("INPUT", { type: "button" }),
    element("BUTTON"),
    element("DIV"),
  ])("leaves out %o, so shortcuts work after using it", (target) => {
    expect(isFormElement(target)).toBe(false);
  });

  it("leaves out no target", () => {
    expect(isFormElement(null)).toBe(false);
  });
});
