import * as React from "react";

import { cn } from "@/lib/utils";
import { type HoverScrollCycle, startHoverScrollCycle } from "./hoverScroll";

/** One line of text that keeps its ellipsis until hovered, then travels to its
 * hidden end, measured since fonts, styling and resizes all change it. The
 * text sets its own direction, so right-to-left text clips and travels from
 * its start on the right. A finger on a touch screen does not hover: it
 * would move the text under itself, where a row's label shows it whole in
 * a tooltip instead. */
export function HoverScrollText({
  className,
  children,
  onPointerEnter,
  onPointerLeave,
  ...props
}: React.ComponentPropsWithoutRef<"span">) {
  const containerRef = React.useRef<HTMLSpanElement>(null);
  const contentRef = React.useRef<HTMLSpanElement>(null);
  // Present exactly while the pointer is inside.
  const cycleRef = React.useRef<HoverScrollCycle | null>(null);

  /** Measure the overflow, mark it, and hand it to a running hover. */
  const measure = React.useCallback((): number => {
    const container = containerRef.current;
    const content = contentRef.current;
    if (container === null || content === null) return 0;
    const maximum = Math.ceil(content.scrollWidth - container.clientWidth);
    container.toggleAttribute("data-leika-hover-scroll-overflow", maximum > 1);
    cycleRef.current?.reconcileMaximum(maximum);
    return maximum;
  }, []);

  React.useLayoutEffect(() => {
    // The box can keep its size while its text grows, so both are observed.
    const observer = new ResizeObserver(() => measure());
    observer.observe(containerRef.current!);
    observer.observe(contentRef.current!);
    // A webfont can widen the text without resizing either box.
    void document.fonts.ready.then(() => measure());
    return () => {
      observer.disconnect();
      cycleRef.current?.stop();
    };
  }, [measure]);

  // New words need not change either observed box.
  React.useLayoutEffect(() => {
    measure();
  }, [children, measure]);

  return (
    <span
      ref={containerRef}
      className={cn("block min-w-0", className)}
      dir="auto"
      data-leika-hover-scroll
      onPointerEnter={(event) => {
        onPointerEnter?.(event);
        if (event.pointerType === "touch") return;
        cycleRef.current?.stop();
        const container = event.currentTarget;
        const content = contentRef.current!;
        const sign = getComputedStyle(container).direction === "rtl" ? 1 : -1;
        // The cycle's onStop clears both marks, however it ends.
        cycleRef.current = startHoverScrollCycle({
          maximum: measure(),
          setPosition: (position) => {
            content.style.transform = `translateX(${sign * position}px)`;
          },
          onStart: () =>
            container.setAttribute("data-leika-hover-scroll-active", ""),
          onStop: () => {
            container.removeAttribute("data-leika-hover-scroll-active");
            content.style.removeProperty("transform");
          },
        });
      }}
      onPointerLeave={(event) => {
        cycleRef.current?.stop();
        cycleRef.current = null;
        onPointerLeave?.(event);
      }}
      {...props}
    >
      <span
        ref={contentRef}
        className="block min-w-0 truncate"
        data-leika-hover-scroll-content
      >
        {children}
      </span>
    </span>
  );
}
