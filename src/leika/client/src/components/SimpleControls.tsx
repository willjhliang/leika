import { ButtonGroup } from "@/components/ui/button-group";
import { Checkbox } from "@/components/ui/checkbox";
import { Progress } from "@/components/ui/progress";
import { Separator } from "@/components/ui/separator";
import { useGuiComponent } from "../ControlPanel/GuiComponentContext";
import type {
  GuiCheckboxMessage,
  GuiHtmlMessage,
  GuiNumberMessage,
  GuiProgressBarMessage,
  GuiVectorMessage,
} from "../WebsocketMessages";
import { GuiInputRow } from "./common";
import { NumericInput } from "./NumericInput";

export function CheckboxComponent({
  uuid,
  value,
  props: { disabled, hint, label },
}: GuiCheckboxMessage) {
  const { setValue } = useGuiComponent();
  return (
    <GuiInputRow {...{ uuid, label, hint, disabled }}>
      {(control) => (
        <Checkbox
          {...control}
          checked={value}
          onCheckedChange={(checked) => setValue(uuid, checked)}
          disabled={disabled}
        />
      )}
    </GuiInputRow>
  );
}

export function NumberInputComponent({
  uuid,
  value,
  props: { label, hint, disabled, min, max, step },
}: GuiNumberMessage) {
  const { setValue } = useGuiComponent();
  return (
    <GuiInputRow {...{ uuid, hint, label, disabled }}>
      {(control) => (
        <NumericInput
          {...control}
          value={value}
          min={min ?? undefined}
          max={max ?? undefined}
          step={step}
          onValueChange={(next) => setValue(uuid, next)}
          disabled={disabled}
        />
      )}
    </GuiInputRow>
  );
}

/** Two or three number fields in one row, each named by the row and its
 * axis. */
export function VectorComponent({
  uuid,
  value,
  props: { hint, label, disabled, min, max, step },
}: GuiVectorMessage) {
  const { setValue } = useGuiComponent();
  return (
    <GuiInputRow {...{ uuid, hint, label, disabled }}>
      {({ id, ...described }) => (
        <ButtonGroup className="w-full min-w-0">
          {value.map((component, index) => (
            <NumericInput
              key={index}
              id={index === 0 ? id : undefined}
              aria-label={`${label ?? "Vector"} ${"xyz"[index]}`}
              {...described}
              value={component}
              onValueChange={(next) =>
                setValue(
                  uuid,
                  value.map((other, place) => (place === index ? next : other)),
                )
              }
              className="min-w-0 flex-1 text-right"
              step={step}
              min={min?.[index]}
              max={max?.[index]}
              disabled={disabled}
            />
          ))}
        </ButtonGroup>
      )}
    </GuiInputRow>
  );
}

/** Python's HTML, kept to the panel's width: long words wrap, and a wide
 * table or image scrolls sideways inside it. */
export function HtmlComponent({ props }: GuiHtmlMessage) {
  return (
    <div
      className="min-w-0 overflow-x-auto [overflow-wrap:anywhere]"
      dangerouslySetInnerHTML={{ __html: props.content }}
    />
  );
}

export function DividerComponent() {
  return <Separator />;
}

export function ProgressBarComponent({
  props: { value, animated },
}: GuiProgressBarMessage) {
  return (
    <Progress
      className={animated ? "motion-safe:animate-pulse" : undefined}
      value={value}
    />
  );
}
