import * as React from "react";
import { Input as InputPrimitive } from "@base-ui/react/input";

import {
  type HoverScrollCycle,
  type InputFocusViewportReset,
  scheduleInputFocusViewportReset,
  startHoverScrollCycle,
} from "@/components/hoverScroll";
import { cn } from "@/lib/utils";

const ACTIVE = "data-leika-hover-scroll-active";

/** While the pointer rests on a blurred input whose text overflows, the shared
 * text cycle scrolls its native viewport. Focus hands the viewport back. */
class InputHoverScroll {
  input: HTMLInputElement | null = null;
  pointerInside = false;
  private cycle: HoverScrollCycle | null = null;
  private blurFrame: number | null = null;
  private focusReset: InputFocusViewportReset | null = null;

  /** Only an active cycle may restore the prefix: native focus, selection and
   * manual scrolling otherwise own scrollLeft. Returns whether it was active. */
  stop(resetOwnedViewport: boolean): boolean {
    const owned = this.input?.hasAttribute(ACTIVE) ?? false;
    this.cycle?.stop();
    this.cycle = null;
    if (resetOwnedViewport && owned) this.input!.scrollLeft = 0;
    return owned;
  }

  begin(input: HTMLInputElement) {
    this.stop(false);
    this.cycle = startHoverScrollCycle({
      maximum: maximumScroll(input),
      setPosition: (position) => {
        input.scrollLeft = position;
      },
      onStart: () => input.setAttribute(ACTIVE, ""),
      onStop: () => input.removeAttribute(ACTIVE),
      shouldStop: () => document.activeElement === input,
    });
  }

  reconcile() {
    if (this.input === null || !this.pointerInside) return;
    this.cycle?.reconcileMaximum(maximumScroll(this.input));
  }

  cancelFocusReset() {
    this.focusReset?.cancel();
    this.focusReset = null;
  }

  /** Pointer focus released hover on pointer-down, so only keyboard or
   * programmatic focus inheriting the animated viewport schedules a reset. */
  focus(input: HTMLInputElement) {
    this.cancelFocusReset();
    if (!this.stop(true)) return;
    this.focusReset = scheduleInputFocusViewportReset({
      reset: () => {
        input.scrollLeft = 0;
      },
      shouldReset: () =>
        this.input === input && document.activeElement === input,
    });
  }

  blur(input: HTMLInputElement) {
    if (this.blurFrame !== null) cancelAnimationFrame(this.blurFrame);
    this.blurFrame = requestAnimationFrame(() => {
      this.blurFrame = null;
      if (
        this.input === input &&
        this.pointerInside &&
        document.activeElement !== input
      ) {
        this.begin(input);
      }
    });
  }

  dispose() {
    this.pointerInside = false;
    if (this.blurFrame !== null) cancelAnimationFrame(this.blurFrame);
    this.blurFrame = null;
    this.cancelFocusReset();
    this.stop(false);
  }
}

function maximumScroll(input: HTMLInputElement): number {
  return Math.max(0, input.scrollWidth - input.clientWidth);
}

export function Input({
  ref,
  className,
  type,
  onPointerEnter,
  onPointerLeave,
  onPointerDown,
  onFocus,
  onBlur,
  ...props
}: React.ComponentProps<"input">) {
  const [hover] = React.useState(() => new InputHoverScroll());

  const setInputRef = React.useCallback(
    (input: HTMLInputElement | null) => {
      hover.input = input;
      if (typeof ref === "function") ref(input);
      else if (ref) ref.current = input;
    },
    [hover, ref],
  );

  React.useLayoutEffect(() => {
    if (hover.input === null) return;
    let mounted = true;
    const reconcile = () => {
      if (mounted) hover.reconcile();
    };
    const observer = new ResizeObserver(reconcile);
    observer.observe(hover.input);
    void document.fonts.ready.then(reconcile);
    return () => {
      mounted = false;
      observer.disconnect();
      hover.dispose();
    };
  }, [hover]);

  // Contents do not change the border box, so value and presentation changes
  // refresh the cached text extent.
  React.useLayoutEffect(() => {
    hover.reconcile();
  }, [hover, className, props.placeholder, props.value, type]);

  return (
    <InputPrimitive
      ref={setInputRef}
      type={type}
      data-slot="input"
      data-leika-hover-scroll-input=""
      className={cn(
        // One text size at every window width: the stock `md:text-sm` keys off
        // viewport width, so a narrow desktop window made the text jump. A
        // finger's gets 16px, below which a phone zooms in on focus.
        "h-8 w-full min-w-0 rounded-lg border border-input bg-transparent px-2.5 py-1 text-sm text-ellipsis pointer-coarse:text-base transition-colors outline-none file:inline-flex file:h-6 file:border-0 file:bg-transparent file:text-sm file:font-medium file:text-foreground placeholder:text-muted-foreground focus-visible:border-ring disabled:pointer-events-none disabled:cursor-not-allowed disabled:bg-input/50 disabled:opacity-50 aria-invalid:border-destructive dark:bg-input/30 dark:disabled:bg-input/80 dark:aria-invalid:border-destructive/50",
        className,
      )}
      onPointerEnter={(event) => {
        onPointerEnter?.(event);
        hover.pointerInside = true;
        hover.stop(true);
        if (document.activeElement !== event.currentTarget) {
          hover.begin(event.currentTarget);
        }
      }}
      onPointerLeave={(event) => {
        hover.pointerInside = false;
        hover.stop(true);
        onPointerLeave?.(event);
      }}
      onPointerDown={(event) => {
        // A blurred cycle is only paint: restore the prefix before the native
        // caret hit test, leaving a focused field's own viewport alone.
        hover.cancelFocusReset();
        hover.stop(true);
        onPointerDown?.(event);
      }}
      onFocus={(event) => {
        hover.focus(event.currentTarget);
        onFocus?.(event);
      }}
      onBlur={(event) => {
        hover.cancelFocusReset();
        onBlur?.(event);
        hover.blur(event.currentTarget);
      }}
      {...props}
    />
  );
}
