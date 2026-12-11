import * as React from "react";
import { Slider as SliderPrimitive } from "@base-ui/react/slider";

import { cn } from "@/lib/utils";

function Slider({
  className,
  defaultValue,
  value,
  min = 0,
  max = 100,
  getThumbAriaLabel,
  showIndicator = true,
  trackClassName,
  trackStyle,
  thumbClassName,
  thumbStyle,
  ...props
}: SliderPrimitive.Root.Props & {
  /** Accessible name for each thumb's range input, by thumb index. */
  getThumbAriaLabel?: (index: number) => string;
  /** Hide the filled range, for tracks that paint their own background. */
  showIndicator?: boolean;
  trackClassName?: string;
  trackStyle?: React.CSSProperties;
  thumbClassName?: string;
  thumbStyle?: React.CSSProperties;
}) {
  const _values = Array.isArray(value)
    ? value
    : Array.isArray(defaultValue)
      ? defaultValue
      : [min, max];
  // Leika: an edge-aligned thumb is placed by measuring the control, and it
  // re-measures from a resize observer that the thumb starts in its layout
  // effect. On the slider's first commit that effect runs before the
  // control's ref is attached, so the observer never starts, and a slider
  // first laid out out of sight (a background tab, a collapsed panel) keeps
  // its thumb and fill hidden until its value changes. Adding the thumbs one
  // commit later, still before paint, lets the observer find the control.
  const [controlMounted, setControlMounted] = React.useState(false);
  React.useLayoutEffect(() => setControlMounted(true), []);

  return (
    <SliderPrimitive.Root
      className={cn("data-horizontal:w-full data-vertical:h-full", className)}
      data-slot="slider"
      defaultValue={defaultValue}
      value={value}
      min={min}
      max={max}
      thumbAlignment="edge"
      {...props}
    >
      <SliderPrimitive.Control className="relative flex w-full touch-none items-center select-none data-disabled:opacity-50 data-vertical:h-full data-vertical:min-h-40 data-vertical:w-auto data-vertical:flex-col">
        <SliderPrimitive.Track
          data-slot="slider-track"
          style={trackStyle}
          className={cn(
            // Leika: a thin translucent track, so it reads on the grey chrome
            // as well as on a card, where the muted fill would vanish.
            "relative grow overflow-hidden rounded-full bg-foreground/10 select-none data-horizontal:h-1 data-horizontal:w-full data-vertical:h-full data-vertical:w-1",
            trackClassName,
          )}
        >
          {showIndicator && (
            <SliderPrimitive.Indicator
              data-slot="slider-range"
              className="bg-primary select-none data-horizontal:h-full data-vertical:w-full"
            />
          )}
        </SliderPrimitive.Track>
        {controlMounted &&
          Array.from({ length: _values.length }, (_, index) => (
            <SliderPrimitive.Thumb
              data-slot="slider-thumb"
              key={index}
              getAriaLabel={getThumbAriaLabel}
              style={thumbStyle}
              className={cn(
                // The thumb is a div wrapping the range input that actually
                // takes focus, so the focus ring keys off the input via `has-`
                // rather than off the thumb itself.
                //
                // Leika: a macOS knob -- white in either theme, lifted by the
                // raised elevation plus a firmer drop so it reads on a white
                // card, ringed in the focus colour when the keys are on it.
                "relative block size-3.5 shrink-0 rounded-full bg-white shadow-[var(--leika-shadow-raised),0_1px_3px_oklch(0_0_0/18%)] transition-shadow select-none after:absolute after:-inset-2 has-[:focus-visible]:ring-3 has-[:focus-visible]:ring-ring/40 has-[:focus-visible]:outline-hidden disabled:pointer-events-none disabled:opacity-50",
                thumbClassName,
              )}
            />
          ))}
      </SliderPrimitive.Control>
    </SliderPrimitive.Root>
  );
}

export { Slider };
