import { PipetteIcon, RotateCcwIcon } from "lucide-react";
import * as React from "react";

import { Button } from "@/components/ui/button";
import { ButtonGroup } from "@/components/ui/button-group";
import { Input } from "@/components/ui/input";
import {
  Popover,
  PopoverContent,
  PopoverDescription,
  PopoverHeader,
  PopoverTitle,
  PopoverTrigger,
} from "@/components/ui/popover";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import { cn } from "@/lib/utils";
import { POPOUT_WIDTH_CLASS } from "../ControlPanel/controlWidth";
import { persisted } from "../utils/persisted";
import * as color from "./colorUtils";
import { HintTooltip } from "./common";
import { HoverScrollText } from "./HoverScrollText";

const FORMATS = ["hex", "rgb", "css", "hsl"] as const;
type Format = (typeof FORMATS)[number];
/** What each format's fields hold, which names them. */
const CHANNELS: Record<Format, string[]> = {
  hex: ["Hex color"],
  rgb: ["Red", "Green", "Blue"],
  css: ["CSS color"],
  hsl: ["Hue", "Saturation", "Lightness"],
};
/** The output format every picker shows, remembered per browser. */
const formatPreference = persisted("leika.color-format.v1", (stored) =>
  FORMATS.includes(stored as Format) ? (stored as Format) : "hex",
);

const HUES = "linear-gradient(90deg,#f00,#ff0,#0f0,#0ff,#00f,#f0f,#f00)";
const CHECKERBOARD =
  'url("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAAMUlEQVQ4T2NkYGAQYcAP3uCTZhw1gGGYhAGBZIA/nYDCgBDAm9BGDWAAJyRCgLaBCAAgXwixzAS0pgAAAABJRU5ErkJggg==") left center';
// The picker's thumbs show colors, so their edge is dark, ringed in the page
// color, to read over any of them; the selection pointer is a bare span.
const POINTER =
  "size-4 rounded-full corner-round border border-black/50 shadow-[0_0_0_1px_var(--background)]";
// The footer fits the eyedropper, format select and fields on one line.
const FOOTER = "h-6 text-xs font-normal leading-none";
const percent = (value: number) => Math.max(0, Math.min(100, value));

type EyeDropper = new () => { open: () => Promise<{ sRGBHex: string }> };

/** A hue or opacity track, its thumb filled with `thumb`. */
function PickerSlider({
  thumb,
  onSlide,
  ...props
}: React.ComponentProps<typeof Slider> & {
  thumb: string;
  onSlide: (value: number) => void;
}) {
  return (
    <Slider
      {...props}
      className="relative h-4 w-full"
      showIndicator={false}
      trackClassName="data-horizontal:h-3"
      thumbClassName={POINTER}
      thumbStyle={{ backgroundColor: thumb }}
      onValueChange={(next) => onSlide(Array.isArray(next) ? next[0] : next)}
    />
  );
}

/** A field that applies each valid keystroke, and shows the value again once
 * it loses focus. `parse` reads its text as a color, or null when invalid. */
function OutputInput({
  value,
  parse,
  onColor,
  className,
  ...props
}: React.ComponentProps<typeof Input> & {
  value: string;
  parse: (text: string) => color.Rgba | null;
  onColor: (value: color.Rgba) => void;
}) {
  // What is typed while the field has focus; null shows the value.
  const [draft, setDraft] = React.useState<string | null>(null);
  const read = (text: string) =>
    text.trim() === "" ? null : parse(text.trim());
  return (
    <Input
      {...props}
      value={draft ?? value}
      // A color code is not prose, nor a form's remembered entry.
      spellCheck={false}
      autoComplete="off"
      aria-invalid={(draft !== null && read(draft) === null) || undefined}
      // The enclosing ButtonGroup rounds the outer corners. Portaled out of
      // the panel, the fields set their own tabular figures. They keep the
      // footer's size for a finger too: at 16px a phone's popover cuts every
      // channel short, though focusing one there zooms the page.
      className={cn(
        FOOTER,
        "min-w-0 px-2 py-0 tabular-nums pointer-coarse:text-xs",
        className,
      )}
      onFocus={() => setDraft(value)}
      onChange={(event) => {
        setDraft(event.currentTarget.value);
        const next = read(event.currentTarget.value);
        if (next !== null) onColor(next);
      }}
      onBlur={() => setDraft(null)}
      onKeyDown={(event) => {
        if (event.key !== "Enter" && event.key !== "Escape") return;
        event.preventDefault();
        // Escape leaves the field, not the popover.
        if (event.key === "Escape") event.stopPropagation();
        event.currentTarget.blur();
      }}
      data-leika-color-output
    />
  );
}

function ColorPicker({
  value,
  alpha,
  disabled,
  selectionRef,
  onValueChange,
}: {
  value: color.Rgba;
  alpha: boolean;
  disabled: boolean;
  selectionRef: React.RefObject<HTMLDivElement | null>;
  onValueChange: (value: color.Rgba) => void;
}) {
  const rgb = value.slice(0, 3) as color.Rgb;
  const rgbText = rgb.join(", ");
  const opacity = (value[3] / 255) * 100;
  // A gray has no hue, and hue 360 is the red of 0, so the picker keeps the
  // HSV it last set and derives one only for a color it did not produce.
  const [draft, setDraft] = React.useState(() => color.rgbToHsv(rgb));
  const hsv = color.colorEqual(color.hsvToRgb(draft), rgb)
    ? draft
    : color.rgbToHsv(rgb);
  const hsl = color.rgbToHsl(rgb).map(Math.round);
  const format = React.useSyncExternalStore(
    formatPreference.subscribe,
    formatPreference.get,
  );
  const eyedropper = (window as typeof window & { EyeDropper?: EyeDropper })
    .EyeDropper;
  const eyedropperLabel = eyedropper && "Pick a color from the screen";

  /** A color with these channels and this color's alpha. */
  const withAlpha = (next: readonly number[]) =>
    [...next.slice(0, 3), value[3]] as color.Rgba;
  /** This color at an opacity in percent. */
  const withOpacity = (next: number) =>
    value.with(3, Math.round((next / 100) * 255)) as color.Rgba;
  const setHsv = (next: color.Hsv) => {
    setDraft(next);
    onValueChange(withAlpha(color.hsvToRgb(next)));
  };
  const pick = (text: string) => {
    const picked = color.parseColor(text);
    if (picked) onValueChange(withAlpha(picked));
  };
  const pointAt = (event: React.PointerEvent<HTMLDivElement>) => {
    const bounds = event.currentTarget.getBoundingClientRect();
    setHsv({
      h: hsv.h,
      s: percent(100 * ((event.clientX - bounds.left) / bounds.width)),
      v: percent(100 * (1 - (event.clientY - bounds.top) / bounds.height)),
    });
  };

  const fields = {
    hex: [color.hexColor(rgb).toUpperCase()],
    rgb: rgb.map(String),
    css: [color.cssColor(value, alpha)],
    hsl: hsl.map(String),
  }[format];
  /** The color one output field's text names, or null when it is invalid. */
  const parseField = (index: number, text: string): color.Rgba | null => {
    if (format === "hex" || format === "css") {
      const shape =
        format === "hex" ? /^#(?:[\da-f]{3}|[\da-f]{6})$/i : /^rgba?\(/i;
      const parsed = shape.test(text) ? color.parseColor(text) : null;
      // Only CSS text can carry an alpha.
      return parsed && (alpha && format === "css" ? parsed : withAlpha(parsed));
    }
    const channel = Number(text);
    const max = format === "rgb" ? 255 : index === 0 ? 360 : 100;
    if (!(channel >= 0 && channel <= max)) return null;
    return withAlpha(
      format === "rgb"
        ? rgb.with(index, Math.round(channel))
        : color.hslToRgb(hsl.with(index, channel)),
    );
  };

  return (
    <div
      className="flex w-full flex-col gap-4"
      data-slot="color-picker"
      data-leika-color-picker
    >
      <div
        ref={selectionRef}
        role="slider"
        tabIndex={disabled ? -1 : 0}
        aria-label="Saturation and brightness"
        aria-valuenow={Math.round(hsv.s)}
        aria-valuetext={`Saturation ${Math.round(hsv.s)}%, brightness ${Math.round(hsv.v)}%`}
        aria-disabled={disabled}
        // `touch-none`: a finger drags the selection, not the page.
        className="relative h-40 w-full cursor-crosshair touch-none field-edge rounded-lg border transition-colors outline-none focus-visible:focus-ring"
        // Longhands, not the shorthand: its padding-box origin sizes the
        // gradients a pixel short of the border box they paint (and the
        // pointer measures), and `repeat` fills that pixel from the far edge.
        style={{
          backgroundImage: `linear-gradient(0deg, rgba(0,0,0,1), rgba(0,0,0,0)),
            linear-gradient(90deg, rgba(255,255,255,1), rgba(255,255,255,0))`,
          backgroundColor: `hsl(${hsv.h}, 100%, 50%)`,
          backgroundOrigin: "border-box",
          backgroundRepeat: "no-repeat",
        }}
        onKeyDown={(event) => {
          // Python may disable the picker while the area has focus.
          if (disabled) return;
          const step = event.shiftKey ? 10 : 1;
          const moves: Record<string, Partial<color.Hsv>> = {
            ArrowLeft: { s: percent(hsv.s - step) },
            ArrowRight: { s: percent(hsv.s + step) },
            ArrowDown: { v: percent(hsv.v - step) },
            ArrowUp: { v: percent(hsv.v + step) },
          };
          if (moves[event.key] === undefined) return;
          event.preventDefault();
          setHsv({ ...hsv, ...moves[event.key] });
        }}
        onPointerDown={(event) => {
          if (disabled) return;
          event.preventDefault();
          event.currentTarget.setPointerCapture(event.pointerId);
          pointAt(event);
        }}
        onPointerMove={(event) => {
          // Python may disable the picker mid-drag.
          if (
            !disabled &&
            event.currentTarget.hasPointerCapture(event.pointerId)
          ) {
            pointAt(event);
          }
        }}
        data-leika-color-selection
      >
        <span
          aria-hidden
          className={cn(
            "pointer-events-none absolute -translate-x-1/2 -translate-y-1/2",
            POINTER,
          )}
          style={{ left: `${hsv.s}%`, top: `${100 - hsv.v}%` }}
          data-leika-color-selection-thumb
        />
      </div>

      <PickerSlider
        value={[hsv.h]}
        max={360}
        disabled={disabled}
        getThumbAriaLabel={() => "Hue"}
        trackStyle={{ backgroundImage: HUES }}
        thumb={`hsl(${hsv.h}, 100%, 50%)`}
        onSlide={(h) => setHsv({ ...hsv, h })}
        data-leika-color-slider="hue"
      />
      {alpha && (
        <PickerSlider
          value={[opacity]}
          max={100}
          disabled={disabled}
          getThumbAriaLabel={() => "Opacity"}
          trackStyle={{
            background: `linear-gradient(to right, rgba(${rgbText}, 0), rgb(${rgbText})), ${CHECKERBOARD}`,
          }}
          thumb={`rgba(${rgbText}, ${opacity / 100})`}
          onSlide={(next) => onValueChange(withOpacity(next))}
          data-leika-color-slider="alpha"
        />
      )}

      <div className="flex min-w-0 items-center gap-2">
        {/* Without `EyeDropper` the pick goes through the platform's color
            panel, which on macOS can sample the screen. WebKit opens it only
            for a real click on a real color input, so the input is laid over
            the button, which then gives up focus and naming. */}
        <span className="relative inline-flex shrink-0">
          <HintTooltip hint={eyedropperLabel}>
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              disabled={disabled}
              aria-hidden={!eyedropper}
              tabIndex={eyedropper ? undefined : -1}
              aria-label={eyedropperLabel}
              onClick={
                eyedropper &&
                (async () => {
                  try {
                    pick((await new eyedropper().open()).sRGBHex);
                  } catch {
                    // Closing the native eyedropper is not an error.
                  }
                })
              }
              data-leika-color-eyedropper
            >
              <PipetteIcon />
            </Button>
          </HintTooltip>
          {eyedropper ? null : (
            <HintTooltip hint="Pick a color with the system color picker, which on macOS can sample the screen">
              <input
                type="color"
                disabled={disabled}
                aria-label="Pick a color with the system color picker"
                // WebKit gives a color input an intrinsic minimum width that
                // only `min-w-0` and `appearance-none` give up.
                className="absolute inset-0 size-full min-h-0 min-w-0 cursor-pointer appearance-none border-0 p-0 opacity-0"
                value={color.hexColor(rgb)}
                onChange={(event) => pick(event.currentTarget.value)}
              />
            </HintTooltip>
          )}
        </span>

        <Select
          value={format}
          onValueChange={(next) => next && formatPreference.set(next)}
          disabled={disabled}
        >
          <SelectTrigger
            size="sm"
            // `data-[size=sm]` outranks a plain height utility.
            className={cn(
              FOOTER,
              "w-[4.5rem] shrink-0 rounded-lg px-2 data-[size=sm]:h-6",
            )}
            aria-label="Color format"
            data-leika-color-format
          >
            <SelectValue>{format.toUpperCase()}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            {FORMATS.map((item) => (
              <SelectItem key={item} value={item} className="text-xs">
                {item.toUpperCase()}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        {/* ButtonGroup owns the shared borders, the end rounding, and raising
            whichever field has focus. The `%` of the opacity field is drawn
            against the group, so every field stays its direct child. */}
        <ButtonGroup
          className={cn(
            "relative w-full min-w-0 flex-1",
            alpha &&
              format !== "css" &&
              "after:pointer-events-none after:absolute after:top-1/2 after:right-2 after:-translate-y-1/2 after:text-xs after:text-muted-foreground after:content-['%']",
          )}
        >
          {fields.map((field, index) => (
            <OutputInput
              key={`${format}-${index}`}
              value={field}
              aria-label={CHANNELS[format][index]}
              disabled={disabled}
              parse={(text) => parseField(index, text)}
              onColor={onValueChange}
            />
          ))}
          {alpha && format !== "css" && (
            <OutputInput
              value={String(Math.round(opacity))}
              aria-label="Opacity percentage"
              disabled={disabled}
              parse={(text) => {
                const next = Number(text);
                return next >= 0 && next <= 100 ? withOpacity(next) : null;
              }}
              onColor={onValueChange}
              // Narrower than an even share, forced past the group's more
              // specific `[&>input]:flex-1`.
              className="min-w-12 flex-[0_1_3.25rem]! pr-5"
            />
          )}
        </ButtonGroup>
      </div>
    </div>
  );
}

/** A color as it sits in a row: a swatch that opens the picker, and a reset
 * beside it once there is something to undo. The trigger takes basis zero,
 * since its own `w-full` would push the reset off a narrow panel, and the
 * popover aligns to the row, since the trigger shortens when the reset shows. */
export function ColorRow({
  id,
  "aria-describedby": describedBy,
  value,
  alpha,
  label,
  text,
  disabled = false,
  className,
  onReset,
  onValueChange,
}: {
  id: string;
  /** The id of the trigger's description. */
  "aria-describedby"?: string;
  value: color.Rgba;
  /** Whether the alpha channel is edited and shown. */
  alpha: boolean;
  /** Names the popover and the reset for assistive technology. */
  label: string;
  /** Trigger text, when the color itself is not what to say. */
  text?: string;
  disabled?: boolean;
  className?: string;
  /** Restores the original color; null when there is nothing to undo. */
  onReset: (() => void) | null;
  onValueChange: (value: color.Rgba) => void;
}) {
  const rowRef = React.useRef<HTMLDivElement>(null);
  const selectionRef = React.useRef<HTMLDivElement>(null);
  const css = color.cssColor(value, alpha);
  return (
    <div
      ref={rowRef}
      className={cn("flex min-w-0 items-center gap-1", className)}
    >
      <Popover>
        <PopoverTrigger
          // On the trigger, not its button: Base UI knows which trigger
          // opened the popover by it, which `aria-expanded` and
          // `data-popup-open` report.
          id={id}
          render={
            <Button
              aria-describedby={describedBy}
              variant="field"
              // 3px on the left matches the swatch's inset above and below.
              className="w-full min-w-0 flex-1 justify-start pl-[3px]"
              disabled={disabled}
              data-leika-color-trigger
            />
          }
        >
          <span
            aria-hidden
            className="size-4 shrink-0 rounded-sm"
            style={{ backgroundColor: css }}
          />
          <HoverScrollText className="flex-1 text-left">
            {text ?? css}
          </HoverScrollText>
        </PopoverTrigger>
        <PopoverContent
          align="end"
          anchor={rowRef}
          className={POPOUT_WIDTH_CLASS}
          initialFocus={(interactionType) =>
            interactionType === "touch" ? true : selectionRef.current
          }
          data-leika-color-popover
        >
          <PopoverHeader className="sr-only">
            <PopoverTitle>{label}</PopoverTitle>
            <PopoverDescription>
              Choose a color by saturation, brightness
              {alpha ? ", hue and opacity" : " and hue"}.
            </PopoverDescription>
          </PopoverHeader>
          <ColorPicker
            {...{ value, alpha, disabled, selectionRef, onValueChange }}
          />
        </PopoverContent>
      </Popover>
      {onReset === null ? null : (
        <HintTooltip hint={`Reset ${label}`}>
          <Button
            type="button"
            variant="ghost"
            size="icon-xs"
            className="shrink-0"
            aria-label={`Reset ${label}`}
            disabled={disabled}
            onClick={onReset}
            data-leika-color-reset
          >
            <RotateCcwIcon />
          </Button>
        </HintTooltip>
      )}
    </div>
  );
}
