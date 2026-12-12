import * as React from "react";
import { Slider as SliderPrimitive } from "@base-ui/react/slider";

import { cn } from "@/lib/utils";

/** How far a finger moves sideways before a slider takes its gesture. */
const TOUCH_SLOP_PX = 8;

/** A touch on a slider, owned by neither the slider nor the browser's scroll
 * until it moves. */
type TouchGesture = {
  x: number;
  y: number;
  owner: "pending" | "slider" | "scroll";
  /** Sets the value the press landed on, for a tap. */
  tap?: () => void;
};

/** A slider. On touch it takes a gesture only once the finger moves sideways,
 * so a vertical swipe across it scrolls the sheet it sits in; until then the
 * value holds, and a tap sets it on release. */
export function Slider({
  className,
  id,
  getThumbAriaLabel,
  getThumbValueText,
  thumbDescribedBy,
  showIndicator = true,
  trackClassName,
  trackStyle,
  thumbClassName,
  thumbStyle,
  onValueChange,
  ...props
}: SliderPrimitive.Root.Props & {
  /** Accessible name for each thumb's range input, by thumb index. */
  getThumbAriaLabel?: (index: number) => string;
  /** Each thumb's value as read aloud, by thumb index; undefined reads the
   * value itself. */
  getThumbValueText?: (index: number) => string | undefined;
  /** The id of what describes every thumb. */
  thumbDescribedBy?: string;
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
  // `id` names the first thumb's range input rather than the root, a group,
  // so a `<label for>` focuses the thumb. Base UI ids the inputs itself.
  const nameFirstInput = React.useCallback(
    (input: HTMLInputElement | null) => {
      if (input !== null && id !== undefined) input.id = id;
    },
    [id],
  );
  const touch = React.useRef<TouchGesture | null>(null);

  return (
    <SliderPrimitive.Root
      className={cn("data-horizontal:w-full", className)}
      data-slot="slider"
      thumbAlignment="edge"
      {...props}
      onValueChange={(value, details) => {
        const gesture = touch.current;
        const byPointer =
          details.reason === "track-press" || details.reason === "drag";
        if (!byPointer || gesture === null || gesture.owner === "slider")
          onValueChange?.(value, details);
        else if (
          gesture.owner === "pending" &&
          details.reason === "track-press"
        )
          gesture.tap = () => onValueChange?.(value, details);
      }}
      onPointerDownCapture={(event) => {
        touch.current =
          event.pointerType === "touch"
            ? { x: event.clientX, y: event.clientY, owner: "pending" }
            : null;
      }}
      onPointerMoveCapture={(event) => {
        const gesture = touch.current;
        if (gesture?.owner !== "pending") return;
        const sideways = Math.abs(event.clientX - gesture.x);
        if (
          sideways >= TOUCH_SLOP_PX &&
          sideways > Math.abs(event.clientY - gesture.y)
        )
          gesture.owner = "slider";
      }}
      // The browser cancels the pointer as it starts scrolling; the touch
      // events Base UI also follows go on arriving, and are ignored.
      onPointerCancel={() => {
        if (touch.current !== null) touch.current.owner = "scroll";
      }}
      onPointerUp={() => {
        if (touch.current?.owner === "pending") touch.current.tap?.();
      }}
    >
      {/* For a mouse or pen, the band before it takes presses 8px either
          side of the track; a finger's swipe beside it scrolls. */}
      <SliderPrimitive.Control className="relative flex w-full touch-pan-y items-center select-none before:absolute before:inset-x-0 pointer-fine:before:-inset-y-2 data-disabled:opacity-50">
        <SliderPrimitive.Track
          data-slot="slider-track"
          style={trackStyle}
          className={cn(
            "relative grow overflow-hidden rounded-full bg-(--leika-well) select-none data-horizontal:h-1 data-horizontal:w-full",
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
              aria-valuetext={getThumbValueText?.(index)}
              aria-describedby={thumbDescribedBy}
              inputRef={index === 0 ? nameFirstInput : undefined}
              style={thumbStyle}
              className={cn(
                // Raised, and white in either scheme, so edged dark: 3:1 or
                // more against the track and the range. The focus ring keys
                // off the range input inside the thumb.
                "relative block size-3 shrink-0 rounded-full corner-round border border-black/50 bg-white shadow-(--leika-shadow-raised) transition-colors select-none after:absolute after:-inset-2 hover:border-ring has-[:focus-visible]:focus-ring active:border-ring disabled:pointer-events-none disabled:opacity-50",
                thumbClassName,
              )}
            />
          ))}
      </SliderPrimitive.Control>
    </SliderPrimitive.Root>
  );
}
