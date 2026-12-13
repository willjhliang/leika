import { SEGMENT_TRACK } from "@/components/ui/surface";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { cn } from "@/lib/utils";
import { useGuiComponent } from "../ControlPanel/GuiComponentContext";
import type {
  GuiButtonGroupMessage,
  GuiToggleGroupMessage,
} from "../WebsocketMessages";
import { GuiButton, GuiInputRow } from "./common";
import { HoverScrollText } from "./HoverScrollText";

/** A row's setting for its item `index`: one value answers for every item,
 * or an array holds one per item. */
function itemSetting<T extends string>(setting: T | T[], index: number): T {
  return Array.isArray(setting) ? setting[index] : setting;
}

/** The row: its controls apart, wrapping rather than scrolling, so no option
 * hides behind an edge. */
const ROW_CLASS = "w-full min-w-0 flex-wrap justify-start gap-1";

/** One control in a row: its label's width, stretched along its line and
 * able to shrink. */
const ITEM_CLASS = "min-w-0 max-w-full flex-auto";

/** A toggle in each colorway, on. Off, it sits flat in its well; on, it is
 * raised for "default", hairline and all, or filled with the accent for
 * "inverse", as a button of that colorway is. */
const TOGGLE_CLASSES: Record<"default" | "inverse", string> = {
  default:
    "aria-pressed:bg-(--leika-raised) aria-pressed:text-foreground aria-pressed:shadow-(--leika-shadow-raised)",
  inverse:
    "aria-pressed:bg-primary aria-pressed:text-primary-foreground aria-pressed:hover:bg-primary/80",
};

/** A row of buttons, each its own. Nothing is selected: the value is the
 * option last pressed, and pressing it again is another press. The row's
 * label names the row; unlabeled, every button reads its own text. */
export default function ButtonGroupComponent({
  uuid,
  props: { hint, label, disabled, options, color },
}: GuiButtonGroupMessage) {
  const { messageSender } = useGuiComponent();
  return (
    <GuiInputRow {...{ uuid, hint, label, disabled }} associateLabel={false}>
      <div id={uuid} className={cn("flex", ROW_CLASS)} data-leika-button-group>
        {options.map((option, index) => (
          <GuiButton
            key={option}
            color={itemSetting(color, index)}
            className={ITEM_CLASS}
            disabled={disabled}
            // A press, as a button's: not coalesced, so presses inside one
            // send interval are each sent, and with no local value, since
            // the row never shows one.
            onClick={() =>
              messageSender(
                {
                  type: "GuiUpdateMessage",
                  uuid,
                  updates: { value: option },
                },
                { coalesce: false },
              )
            }
          >
            <HoverScrollText>{option}</HoverScrollText>
          </GuiButton>
        ))}
      </div>
    </GuiInputRow>
  );
}

/** A row of toggles: one ToggleGroup, so a single choice spans the row, with
 * each toggle a segment in a well of its own, a button's height. */
export function ToggleGroupComponent({
  uuid,
  value,
  props: { hint, label, disabled, options, color, multiple, required },
}: GuiToggleGroupMessage) {
  const { setValue } = useGuiComponent();
  return (
    <GuiInputRow {...{ uuid, hint, label, disabled }} associateLabel={false}>
      <ToggleGroup
        id={uuid}
        value={value}
        multiple={multiple}
        disabled={disabled}
        onValueChange={(next) => {
          // Controlled: declining the change leaves a required row as it was.
          if (required && next.length === 0) return;
          // In declaration order, so equal sets read the same everywhere.
          setValue(
            uuid,
            options.filter((option) => next.includes(option)),
          );
        }}
        className={ROW_CLASS}
      >
        {options.map((option, index) => (
          <div key={option} className={cn("flex", ITEM_CLASS, SEGMENT_TRACK)}>
            <ToggleGroupItem
              value={option}
              className={cn(
                ITEM_CLASS,
                "px-1.5",
                TOGGLE_CLASSES[itemSetting(color, index)],
              )}
              data-leika-toggle
              data-leika-button-color={itemSetting(color, index)}
            >
              <HoverScrollText>{option}</HoverScrollText>
            </ToggleGroupItem>
          </div>
        ))}
      </ToggleGroup>
    </GuiInputRow>
  );
}
