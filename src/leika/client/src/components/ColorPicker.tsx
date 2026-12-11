import { PipetteIcon, RotateCcwIcon } from "lucide-react";
import * as React from "react";

import {
  colorEqual,
  cssColor,
  hexColor,
  hslToRgb,
  hsvToRgb,
  parseColor,
  rgbToHsl,
  rgbToHsv,
  type Hsv,
  type Rgb,
  type Rgba,
} from "./colorUtils";
import { Button } from "@/components/ui/button";
import { ButtonGroup } from "@/components/ui/button-group";
import { Input } from "@/components/ui/input";
import { Slider } from "@/components/ui/slider";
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
import { cn } from "@/lib/utils";
import { persisted } from "../utils/persisted";
import { HoverScrollText } from "./HoverScrollText";
import { POPOUT_WIDTH_CLASS } from "../ControlPanel/controlWidth";

const FORMATS = ["hex", "rgb", "css", "hsl"] as const;
type ColorFormat = (typeof FORMATS)[number];
/** The output format every picker shows, remembered per browser. */
const formatPreference = persisted(
  "leika.color-format.v1",
  (stored): ColorFormat =>
    FORMATS.includes(stored as ColorFormat) ? (stored as ColorFormat) : "hex",
);

const CHECKERBOARD =
  'url("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAAMUlEQVQ4T2NkYGAQYcAP3uCTZhw1gGGYhAGBZIA/nYDCgBDAm9BGDWAAJyRCgLaBCAAgXwixzAS0pgAAAABJRU5ErkJggg==") left center';
// A white ring lifted like a slider knob, so it reads over any color in either
// theme. On the slider thumbs it replaces the knob's own fill and shadow.
const COLOR_POINTER_CLASS =
  "size-4 rounded-full border-2 border-white shadow-[0_0_0_1px_oklch(0_0_0/18%),0_1px_3px_oklch(0_0_0/25%)]";
// The footer fits the eyedropper, format select and fields on one line.
const FOOTER_CONTROL_CLASS = "h-6 text-xs font-normal leading-none";
const clamp01 = (value: number) => Math.max(0, Math.min(1, value));

type EyeDropperConstructor = new () => {
  open: () => Promise<{ sRGBHex: string }>;
};

function PickerSlider({
  value,
  max,
  label,
  disabled,
  trackClassName,
  trackStyle,
  thumbColor,
  onValueChange,
  testId,
}: {
  value: number;
  max: number;
  label: string;
  disabled: boolean;
  trackClassName?: string;
  trackStyle?: React.CSSProperties;
  thumbColor: string;
  onValueChange: (value: number) => void;
  testId: string;
}) {
  return (
    <Slider
      value={[value]}
      min={0}
      max={max}
      step={1}
      disabled={disabled}
      className="relative h-4 w-full"
      getThumbAriaLabel={() => label}
      showIndicator={false}
      trackClassName={cn("data-horizontal:h-3", trackClassName)}
      trackStyle={trackStyle}
      thumbClassName={COLOR_POINTER_CLASS}
      thumbStyle={{ backgroundColor: thumbColor }}
      onValueChange={(next) => {
        const scalar = Array.isArray(next) ? next[0] : next;
        if (scalar !== undefined) onValueChange(scalar);
      }}
      data-leika-color-slider={testId}
    />
  );
}

/** A field that applies each valid keystroke, and shows the value again once
 * it loses focus. `onValueChange` returns whether the text was valid. */
function OutputInput({
  value,
  label,
  className,
  disabled,
  onValueChange,
}: {
  value: string;
  label: string;
  className?: string;
  disabled: boolean;
  onValueChange: (value: string) => boolean;
}) {
  // What is typed while the field has focus; null shows the value.
  const [draft, setDraft] = React.useState<string | null>(null);
  const [invalid, setInvalid] = React.useState(false);

  return (
    <Input
      value={draft ?? value}
      disabled={disabled}
      aria-label={label}
      aria-invalid={invalid || undefined}
      // The enclosing ButtonGroup rounds the outer corners.
      className={cn(FOOTER_CONTROL_CLASS, "min-w-0 px-2 py-0", className)}
      onFocus={() => setDraft(value)}
      onChange={(event) => {
        const next = event.currentTarget.value;
        setDraft(next);
        setInvalid(next.trim() === "" || !onValueChange(next.trim()));
      }}
      onBlur={() => {
        setDraft(null);
        setInvalid(false);
      }}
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
  value: Rgba;
  alpha: boolean;
  disabled: boolean;
  selectionRef: React.RefObject<HTMLDivElement | null>;
  onValueChange: (value: Rgba) => void;
}) {
  const rgb = value.slice(0, 3) as Rgb;
  const opacity = (value[3] / 255) * 100;
  // Hue cannot always be recovered from the color: a grey or black has none,
  // and hue 360 is the same red as 0. So the picker keeps the HSV it last set,
  // and derives one only for a color it did not produce.
  const [draftHsv, setDraftHsv] = React.useState<Hsv>(() => rgbToHsv(rgb));
  const hsv = colorEqual(hsvToRgb(draftHsv), rgb) ? draftHsv : rgbToHsv(rgb);
  const outputFormat = React.useSyncExternalStore(
    formatPreference.subscribe,
    formatPreference.get,
  );
  const [dragging, setDragging] = React.useState(false);

  const setRgb = (next: readonly number[]) =>
    onValueChange([next[0], next[1], next[2], value[3]]);
  const setHsv = (next: Hsv) => {
    setDraftHsv(next);
    setRgb(hsvToRgb(next));
  };
  const setOpacity = (percent: number) =>
    onValueChange([...rgb, Math.round((percent / 100) * 255)]);

  const updateSelection = (clientX: number, clientY: number) => {
    const element = selectionRef.current;
    if (!element || disabled) return;
    const bounds = element.getBoundingClientRect();
    setHsv({
      h: hsv.h,
      s: 100 * clamp01((clientX - bounds.left) / bounds.width),
      v: 100 * (1 - clamp01((clientY - bounds.top) / bounds.height)),
    });
  };

  const eyedropper = (
    window as typeof window & { EyeDropper?: EyeDropperConstructor }
  ).EyeDropper;
  const pickFromScreen = async () => {
    if (disabled || !eyedropper) return;
    try {
      const picked = parseColor((await new eyedropper().open()).sRGBHex);
      if (picked) setRgb(picked);
    } catch {
      // Closing the native eyedropper is expected and requires no UI error.
    }
  };

  const hsl = rgbToHsl(rgb).map(Math.round) as [number, number, number];
  const output = {
    hex: [hexColor(rgb).toUpperCase()],
    rgb: rgb.map(String),
    css: [cssColor(value, alpha)],
    hsl: hsl.map(String),
  }[outputFormat];

  /** Apply one output field's text; false when it is not a valid entry. */
  const updateOutput = (index: number, text: string): boolean => {
    if (outputFormat === "hex" || outputFormat === "css") {
      const pattern =
        outputFormat === "hex" ? /^#(?:[\da-f]{3}|[\da-f]{6})$/i : /^rgba?\(/i;
      const parsed = pattern.test(text) ? parseColor(text) : null;
      if (parsed === null) return false;
      // Only CSS text can carry an alpha.
      if (alpha && outputFormat === "css") onValueChange(parsed);
      else setRgb(parsed);
      return true;
    }
    const channel = Number(text);
    const max = outputFormat === "rgb" ? 255 : index === 0 ? 360 : 100;
    if (!Number.isFinite(channel) || channel < 0 || channel > max) return false;
    if (outputFormat === "rgb") {
      setRgb(
        rgb.map((current, i) => (i === index ? Math.round(channel) : current)),
      );
    } else {
      setRgb(
        hslToRgb(
          hsl.map((current, i) => (i === index ? channel : current)) as [
            number,
            number,
            number,
          ],
        ),
      );
    }
    return true;
  };

  return (
    <div
      className="flex w-full flex-col gap-4"
      data-slot="color-picker"
      data-leika-color-picker
    >
      <div
        ref={selectionRef}
        role="group"
        tabIndex={disabled ? -1 : 0}
        aria-label="Color saturation and brightness"
        aria-disabled={disabled}
        className="relative h-40 w-full cursor-crosshair rounded-lg border border-input transition-colors outline-none focus-visible:border-ring"
        // Longhands, not the `background` shorthand. A gradient is sized to its
        // origin box but painted across the clip box (the border box), so the
        // default padding origin leaves it a pixel short, and `repeat` fills
        // that pixel with the start of the next tile: a seam of the opposite
        // edge's color. The border box is also what the pointer measures.
        style={{
          backgroundImage: `linear-gradient(0deg, rgba(0,0,0,1), rgba(0,0,0,0)),
            linear-gradient(90deg, rgba(255,255,255,1), rgba(255,255,255,0))`,
          backgroundColor: `hsl(${hsv.h}, 100%, 50%)`,
          backgroundOrigin: "border-box",
          backgroundRepeat: "no-repeat",
        }}
        onKeyDown={(event) => {
          const step = event.shiftKey ? 10 : 1;
          const moves: Record<string, Partial<Hsv>> = {
            ArrowLeft: { s: Math.max(0, hsv.s - step) },
            ArrowRight: { s: Math.min(100, hsv.s + step) },
            ArrowDown: { v: Math.max(0, hsv.v - step) },
            ArrowUp: { v: Math.min(100, hsv.v + step) },
          };
          const move = moves[event.key];
          if (move === undefined) return;
          event.preventDefault();
          setHsv({ ...hsv, ...move });
        }}
        onPointerDown={(event) => {
          if (disabled) return;
          event.preventDefault();
          event.currentTarget.setPointerCapture(event.pointerId);
          setDragging(true);
          updateSelection(event.clientX, event.clientY);
        }}
        onPointerMove={(event) => {
          if (dragging) updateSelection(event.clientX, event.clientY);
        }}
        onPointerUp={(event) => {
          setDragging(false);
          if (event.currentTarget.hasPointerCapture(event.pointerId)) {
            event.currentTarget.releasePointerCapture(event.pointerId);
          }
        }}
        onPointerCancel={() => setDragging(false)}
        data-leika-color-selection
      >
        <span
          aria-hidden
          className={cn(
            "pointer-events-none absolute -translate-x-1/2 -translate-y-1/2",
            COLOR_POINTER_CLASS,
          )}
          style={{ left: `${hsv.s}%`, top: `${100 - hsv.v}%` }}
          data-leika-color-selection-thumb
        />
      </div>

      <PickerSlider
        value={hsv.h}
        max={360}
        label="Hue"
        disabled={disabled}
        trackClassName="bg-[linear-gradient(90deg,#FF0000,#FFFF00,#00FF00,#00FFFF,#0000FF,#FF00FF,#FF0000)]"
        thumbColor={`hsl(${hsv.h}, 100%, 50%)`}
        onValueChange={(hue) => setHsv({ ...hsv, h: hue })}
        testId="hue"
      />

      {alpha && (
        <PickerSlider
          value={opacity}
          max={100}
          label="Opacity"
          disabled={disabled}
          trackStyle={{
            background: `linear-gradient(to right, rgba(${rgb.join(", ")}, 0), rgb(${rgb.join(", ")})), ${CHECKERBOARD}`,
          }}
          thumbColor={`rgba(${rgb.join(", ")}, ${opacity / 100})`}
          onValueChange={setOpacity}
          testId="alpha"
        />
      )}

      <div className="flex min-w-0 items-center gap-2">
        {/* Without `EyeDropper` the pick goes through the platform's color
            panel, which on macOS carries a screen sampler. Only a real click on
            a real color input opens it in WebKit, so the input is laid over the
            button, which is then decoration and gives up focus and naming. */}
        <span className="relative inline-flex shrink-0">
          <Button
            type="button"
            variant="outline"
            size="icon-xs"
            disabled={disabled}
            aria-hidden={!eyedropper}
            tabIndex={eyedropper ? undefined : -1}
            aria-label={eyedropper ? "Pick a color from the screen" : undefined}
            title={eyedropper ? "Pick a color from the screen" : undefined}
            onClick={eyedropper ? pickFromScreen : undefined}
            data-leika-color-eyedropper
          >
            <PipetteIcon />
          </Button>
          {eyedropper ? null : (
            <input
              type="color"
              disabled={disabled}
              aria-label="Pick a color with the system color picker"
              title="Pick a color with the system color picker, which on macOS can sample the screen"
              // WebKit gives a color input an intrinsic minimum width that only
              // `min-w-0` and `appearance-none` give up.
              className="absolute inset-0 size-full min-h-0 min-w-0 cursor-pointer appearance-none border-0 p-0 opacity-0"
              value={hexColor(rgb)}
              onChange={(event) => {
                const picked = parseColor(event.currentTarget.value);
                if (picked) setRgb(picked);
              }}
              data-leika-color-native
            />
          )}
        </span>

        <Select
          value={outputFormat}
          onValueChange={(next) => {
            if (next) formatPreference.set(next);
          }}
          disabled={disabled}
        >
          <SelectTrigger
            size="sm"
            className={cn(
              FOOTER_CONTROL_CLASS,
              // `data-[size=sm]` outranks a plain height utility.
              "w-[4.5rem] shrink-0 px-2 data-[size=sm]:h-6",
            )}
            aria-label="Color format"
            data-leika-color-format
          >
            <SelectValue>{outputFormat.toUpperCase()}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            {FORMATS.map((item) => (
              <SelectItem key={item} value={item} className="text-xs">
                {item.toUpperCase()}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        {/* ButtonGroup owns the shared borders, end rounding, and raising
            whichever field has focus. */}
        <ButtonGroup className="relative w-full min-w-0 flex-1">
          {output.map((channel, index) => (
            <OutputInput
              key={`${outputFormat}-${index}`}
              value={channel}
              label={`${outputFormat.toUpperCase()} color value ${index + 1}`}
              disabled={disabled}
              onValueChange={(next) => updateOutput(index, next)}
            />
          ))}
          {alpha && outputFormat !== "css" && (
            <>
              <OutputInput
                value={String(Math.round(opacity))}
                label="Opacity percentage"
                disabled={disabled}
                onValueChange={(text) => {
                  const percent = Number(text);
                  if (!(percent >= 0 && percent <= 100)) return false;
                  setOpacity(percent);
                  return true;
                }}
                // Narrower than an even share, forced past the group's more
                // specific `[&>input]:flex-1`.
                className="min-w-12 flex-[0_1_3.25rem]! pr-5"
              />
              {/* Placed against the group, so every field stays its direct
                  child. */}
              <span
                aria-hidden
                className="pointer-events-none absolute top-1/2 right-2 -translate-y-1/2 text-xs text-muted-foreground"
              >
                %
              </span>
            </>
          )}
        </ButtonGroup>
      </div>
    </div>
  );
}

/** A color as it sits in a row: a swatch that opens the picker, and a reset
 * beside it once there is something to undo. Used by the GUI's color inputs
 * and the settings pane's accent.
 *
 * The trigger takes basis zero rather than its own `w-full`, which would push
 * the reset off a narrow panel; and the popover aligns to the row, since the
 * trigger shortens when the reset appears. */
export function ColorRow({
  id,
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
  value: Rgba;
  /** Whether the alpha channel is edited and shown. */
  alpha: boolean;
  /** Names the popover and the reset for assistive technology. */
  label: string;
  /** Trigger text, when the color itself is not what to say. */
  text?: string;
  disabled?: boolean;
  /** Extra classes for the row itself, not the controls in it. */
  className?: string;
  /** What to undo to, or null when there is nothing to undo. */
  onReset: (() => void) | null;
  onValueChange: (value: Rgba) => void;
}) {
  const rowRef = React.useRef<HTMLDivElement>(null);
  const selectionRef = React.useRef<HTMLDivElement>(null);
  const css = cssColor(value, alpha);
  return (
    <div
      ref={rowRef}
      className={cn("flex min-w-0 items-center gap-1", className)}
    >
      <Popover>
        <PopoverTrigger
          render={
            <Button
              id={id}
              variant="outline"
              // 3px on the left matches the swatch's inset above and below.
              className="w-full min-w-0 flex-1 justify-start pl-[3px] font-normal"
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
              Choose a color by saturation, brightness, hue
              {alpha ? ", and opacity" : ""}.
            </PopoverDescription>
          </PopoverHeader>
          <ColorPicker
            value={value}
            alpha={alpha}
            disabled={disabled}
            selectionRef={selectionRef}
            onValueChange={onValueChange}
          />
        </PopoverContent>
      </Popover>
      {onReset === null ? null : (
        // The same outlined icon button as the eyedropper.
        <Button
          type="button"
          variant="outline"
          size="icon-xs"
          className="shrink-0"
          aria-label={`Reset ${label}`}
          title={`Reset ${label}`}
          disabled={disabled}
          onClick={onReset}
          data-leika-color-reset
        >
          <RotateCcwIcon />
        </Button>
      )}
    </div>
  );
}
