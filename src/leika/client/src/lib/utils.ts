import { clsx, type ClassValue } from "clsx";
import { createElement, type ComponentProps, type ElementType } from "react";
import { twMerge } from "tailwind-merge";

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
