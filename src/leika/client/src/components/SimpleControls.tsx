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
import { GuiInputRow, NumericInput } from "./common";

export function CheckboxComponent({
  uuid,
  value,
  props: { disabled, hint, label },
}: GuiCheckboxMessage) {
  const { setValue } = useGuiComponent();
  return (
    <GuiInputRow {...{ uuid, label, hint, disabled }}>
      <Checkbox
        id={uuid}
        checked={value}
        onCheckedChange={(checked) => setValue(uuid, checked)}
        disabled={disabled}
      />
    </GuiInputRow>
  );
}

export function NumberInputComponent({
  uuid,
  value,
  props: { label, hint, disabled, _precision: precision, min, max, step },
}: GuiNumberMessage) {
  const { setValue } = useGuiComponent();
  return (
    <GuiInputRow {...{ uuid, hint, label, disabled }}>
      <NumericInput
        id={uuid}
        value={value}
        precision={precision}
        min={min ?? undefined}
        max={max ?? undefined}
        step={step}
        onValueChange={(next) => setValue(uuid, next)}
        disabled={disabled}
      />
    </GuiInputRow>
  );
}

/** Two or three number fields in one row. */
export function VectorComponent({
  uuid,
  value,
  props: { hint, label, disabled, min, max, step, _precision: precision },
}: GuiVectorMessage) {
  const { setValue } = useGuiComponent();
  return (
    <GuiInputRow {...{ uuid, hint, label, disabled }}>
      <ButtonGroup className="w-full min-w-0">
        {value.map((component, index) => (
          <NumericInput
            key={index}
            id={index === 0 ? uuid : undefined}
            aria-label={`Component ${index + 1}`}
            value={component}
            onValueChange={(next) =>
              setValue(
                uuid,
                value.map((other, place) => (place === index ? next : other)),
              )
            }
            className="min-w-0 flex-1 text-right"
            precision={precision}
            step={step}
            min={min?.[index]}
            max={max?.[index]}
            disabled={disabled}
          />
        ))}
      </ButtonGroup>
    </GuiInputRow>
  );
}

export function HtmlComponent({ props }: GuiHtmlMessage) {
  return <div dangerouslySetInnerHTML={{ __html: props.content }} />;
}

export function DividerComponent() {
  return <Separator />;
}

export function ProgressBarComponent({
  props: { value, animated },
}: GuiProgressBarMessage) {
  return (
    <Progress
      className={animated ? "animate-pulse" : undefined}
      value={value}
    />
  );
}
