import { clsx, type ClassValue } from "clsx";
import { createElement, type ComponentProps, type ElementType } from "react";
import { extendTailwindMerge, validators } from "tailwind-merge";

/** Tailwind's merge, told that `field-edge` is a border color, so a caller's
 * `border-black/50` replaces it rather than losing to it, and that
 * `panel-surface-*` is one surface, so a caller's replaces a primitive's. */
const twMerge = extendTailwindMerge<"panel-surface">({
  extend: {
    classGroups: {
      "border-color": ["field-edge", "field-edge-hover"],
      "panel-surface": [{ "panel-surface": [validators.isAny] }],
    },
  },
});

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/** A component rendering `component` tagged with `data-slot` and any
 * `fixedProps`, its classes merged before the caller's `className`. */
export function slotted<T extends ElementType>(
  component: T,
  slot: string,
  baseClassName?: string,
  fixedProps?: object,
) {
  return function Slotted({ className, ...props }: ComponentProps<T>) {
    return createElement(component, {
      "data-slot": slot,
      ...fixedProps,
      className: cn(baseClassName, className) || undefined,
      ...props,
    });
  };
}
