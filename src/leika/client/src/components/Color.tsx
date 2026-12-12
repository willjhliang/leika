import { useGuiComponent } from "../ControlPanel/GuiComponentContext";
import { GuiColorMessage } from "../WebsocketMessages";
import { ColorRow } from "./ColorPicker";
import { colorEqual, type Rgba } from "./colorUtils";
import { GuiInputRow } from "./common";
import { hintIdOf } from "./hintId";

/** A swatch and popover editor for an RGB color, or an RGBA one with four
 * channels. The reset restores the value Python declared the row with. */
export default function ColorComponent({
  uuid,
  value,
  props: { label, hint, disabled, _initial_value: initial },
}: GuiColorMessage) {
  const { setValue } = useGuiComponent();
  const alpha = value.length === 4;
  const update = (next: GuiColorMessage["value"]) => {
    if (!colorEqual(next, value)) setValue(uuid, next);
  };
  return (
    <GuiInputRow {...{ uuid, hint, label, disabled }}>
      <ColorRow
        id={uuid}
        describedBy={hintIdOf(uuid, hint)}
        value={alpha ? (value as Rgba) : [...value, 255]}
        alpha={alpha}
        label={label ?? "Color"}
        disabled={disabled}
        onReset={colorEqual(value, initial) ? null : () => update(initial)}
        onValueChange={(rgba) =>
          update(alpha ? rgba : [rgba[0], rgba[1], rgba[2]])
        }
      />
    </GuiInputRow>
  );
}
