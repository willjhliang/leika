import * as React from "react";
import { Slider as SliderPrimitive } from "@base-ui/react/slider";

import { cn } from "@/lib/utils";

export function Slider({
  className,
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
  const values = props.value ?? props.defaultValue;
  const thumbCount = Array.isArray(values) ? values.length : 1;
  // An edge-aligned thumb's resize observer, started in its layout effect,
  // misses the control's ref on the first commit, so a slider laid out of
  // sight kept its thumb hidden. Mounting thumbs a commit later fixes that.
  const [controlMounted, setControlMounted] = React.useState(false);
  React.useLayoutEffect(() => setControlMounted(true), []);

  return (
    <SliderPrimitive.Root
      className={cn("data-horizontal:w-full", className)}
      data-slot="slider"
      thumbAlignment="edge"
      {...props}
    >
      <SliderPrimitive.Control className="relative flex w-full touch-none items-center select-none data-disabled:opacity-50">
        <SliderPrimitive.Track
          data-slot="slider-track"
          style={trackStyle}
          className={cn(
            "relative grow overflow-hidden rounded-full bg-muted select-none data-horizontal:h-1 data-horizontal:w-full",
            trackClassName,
          )}
        >
          {showIndicator && (
            <SliderPrimitive.Indicator
              data-slot="slider-range"
              className="bg-primary select-none data-horizontal:h-full"
            />
          )}
        </SliderPrimitive.Track>
        {controlMounted &&
          Array.from({ length: thumbCount }, (_, index) => (
            <SliderPrimitive.Thumb
              data-slot="slider-thumb"
              key={index}
              getAriaLabel={getThumbAriaLabel}
              style={thumbStyle}
              className={cn(
                // The focus border keys off the range input inside the thumb.
                "relative block size-3 shrink-0 rounded-full border border-input bg-white transition-colors select-none after:absolute after:-inset-2 hover:border-ring has-[:focus-visible]:border-ring has-[:focus-visible]:outline-hidden active:border-ring disabled:pointer-events-none disabled:opacity-50",
                thumbClassName,
              )}
            />
          ))}
      </SliderPrimitive.Control>
    </SliderPrimitive.Root>
  );
}
