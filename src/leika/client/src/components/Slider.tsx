import * as React from "react";

import { Separator } from "@/components/ui/separator";
import { Slider } from "@/components/ui/slider";
import { useGuiComponent } from "../ControlPanel/GuiComponentContext";
import { usePointerDrag } from "../hooks/usePointerDrag";
import { contentWidth, textMeasure } from "../hooks/useTextFit";
import type {
  GuiMultiSliderMessage,
  GuiSliderMessage,
} from "../WebsocketMessages";
import { GuiInputRow } from "./common";
import { NumericInput } from "./NumericInput";
import { formatNumber } from "./numberInputUtils";
import {
  defaultMarks,
  markLabelMaxWidths,
  snapSliderValue,
  type SliderMark,
} from "./sliderValues";

/** A slider, or with several handles a range slider, its marks under it. A
 * thumb at a labeled mark reads the label as its value. */
export default function SliderComponent(
  message: GuiSliderMessage | GuiMultiSliderMessage,
) {
  const { uuid, value, props } = message;
  const { label, hint, disabled, min, max, step } = props;
  const multi = message.type === "GuiMultiSliderMessage" ? message.props : null;
  const { setValue } = useGuiComponent();
  const [dragging, startDrag] = usePointerDrag();
  // Stable while the value is, like the thumb labels: a drag renders the
  // slider for the value it moves and nothing else.
  const values = React.useMemo(() => [value].flat(), [value]);
  const name = label ?? "Value";
  const handles = multi !== null;
  const thumbLabel = React.useCallback(
    (index: number) => (handles ? `${name} handle ${index + 1}` : name),
    [handles, name],
  );
  const thumbValueText = (index: number) =>
    props.marks?.find((mark) => mark.value === values[index])?.label ??
    undefined;

  const update = (next: number | readonly number[]) => {
    // Disabled mid-drag, Base UI still reports the pointer.
    if (disabled) return;
    let items = [next].flat();
    if (multi) {
      items = items.map((item) => snapSliderValue(item, min, max, step));
      if (multi.fixed_endpoints) {
        items[0] = values[0];
        items[items.length - 1] = values.at(-1)!;
      }
    }
    if (items.some((item, index) => !Object.is(item, values[index])))
      setValue(uuid, multi ? items : items[0]);
  };

  return (
    <GuiInputRow {...{ uuid, hint, label, disabled }} hintDisabled={dragging}>
      {({ id, "aria-describedby": describedBy }) => (
        <div className="flex items-center gap-2">
          <div
            className="min-w-0 flex-1"
            data-leika-slider={multi ? "multi" : ""}
          >
            <Slider
              id={id}
              getThumbAriaLabel={thumbLabel}
              getThumbValueText={thumbValueText}
              thumbDescribedBy={describedBy}
              value={values}
              min={min}
              max={max}
              step={step}
              // Page Up and Down, and Shift with an arrow, move ten steps.
              largeStep={10 * step}
              minStepsBetweenValues={
                multi && step > 0
                  ? Math.max(0, Math.ceil((multi.min_range ?? step) / step))
                  : undefined
              }
              thumbCollisionBehavior="none"
              disabled={disabled}
              onPointerDown={startDrag}
              onValueChange={update}
            />
            <SliderAnnotations
              marks={props.marks ?? defaultMarks(min, max)}
              min={min}
              max={max}
            />
          </div>
          {message.type === "GuiSliderMessage" && message.props.show_value ? (
            <NumericInput
              aria-label={`${name} value`}
              aria-describedby={describedBy}
              className="w-16"
              value={message.value}
              onValueChange={(next) => setValue(uuid, next)}
              min={min}
              max={max}
              step={step}
              disabled={disabled}
            />
          ) : null}
        </div>
      )}
    </GuiInputRow>
  );
}

/** The most significant digits a number labeling a mark shows. */
const MARK_DIGITS = 6;

/** A label's whole text. */
const labelText = (label: string | number) =>
  typeof label === "number" ? formatNumber(label, MARK_DIGITS) : label;

/** A tick per mark under the track, and its label, measured so neighboring
 * labels share the room between them. A number then writes as many of its
 * digits as fit its share; text that does not fit is cut short. */
function SliderAnnotations({
  marks,
  min,
  max,
}: {
  marks: SliderMark[];
  min: number;
  max: number;
}) {
  const positions = marks.map((mark) =>
    max === min
      ? 0
      : Math.min(100, Math.max(0, ((mark.value - min) / (max - min)) * 100)),
  );
  const trackRef = React.useRef<HTMLDivElement>(null);

  // Keyed by content: a parent may rebuild equal marks on every render, which
  // must not recreate the observer.
  const layout = JSON.stringify(
    marks.map((mark, index) => [positions[index], mark.label ?? null]),
  );
  // Each label's room, as a percentage of the track, and its text, for the
  // marks measured; until then, the whole track and the whole text.
  const [measured, setMeasured] = React.useState<{
    layout: string;
    widths: number[];
    texts: (string | null)[];
  } | null>(null);
  const fitted = measured?.layout === layout ? measured : null;
  React.useLayoutEffect(() => {
    const track = trackRef.current;
    if (track === null) return;
    let mounted = true;
    const measure = () => {
      const room = contentWidth(track);
      if (!mounted || room === 0) return;
      const width = textMeasure(track);
      const texts = marks.map(({ label }) =>
        label == null ? null : labelText(label),
      );
      const widths = markLabelMaxWidths(
        positions,
        texts.map((text) => (text === null ? 0 : (width(text) / room) * 100)),
      );
      marks.forEach(({ label }, index) => {
        if (typeof label === "number")
          texts[index] = formatNumber(
            label,
            MARK_DIGITS,
            (text) => width(text) <= (widths[index] * room) / 100,
          );
      });
      const next = { layout, widths, texts };
      setMeasured((current) =>
        JSON.stringify(current) === JSON.stringify(next) ? current : next,
      );
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(track);
    void document.fonts.ready.then(measure);
    return () => {
      mounted = false;
      observer.disconnect();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [layout]);

  return (
    <div
      // Overlapping the slider at `z-index: auto` and later in the DOM, it
      // would otherwise take the lower half of the thumb's hit area.
      className="pointer-events-none relative h-5 text-xs text-muted-foreground"
      aria-hidden
      data-leika-slider-annotations
      ref={trackRef}
    >
      {marks.map((mark, index) => {
        const style = {
          left: `${positions[index]}%`,
          transform: `translateX(-${positions[index]}%)`,
        };
        return (
          <React.Fragment key={`${mark.value}-${index}`}>
            <Separator
              orientation="vertical"
              className="absolute h-1"
              style={style}
              data-leika-slider-mark
            />
            {mark.label == null ? null : (
              <span
                className="absolute top-1 block truncate whitespace-nowrap"
                style={{
                  ...style,
                  maxWidth: `${fitted?.widths[index] ?? 100}%`,
                }}
                data-leika-slider-mark-label
              >
                {fitted?.texts[index] ?? labelText(mark.label)}
              </span>
            )}
          </React.Fragment>
        );
      })}
    </div>
  );
}
