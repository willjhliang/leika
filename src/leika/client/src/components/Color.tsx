import * as React from "react";

import { useGuiComponent } from "../ControlPanel/GuiComponentContext";
import { GuiColorMessage } from "../WebsocketMessages";
import { ColorRow } from "./ColorPicker";
import { colorEqual, type Rgba } from "./colorUtils";
import { GuiInputRow } from "./common";

/** A swatch and popover editor for an RGB color, or an RGBA one with four
 * channels. */
export default function ColorComponent({
  uuid,
  value,
  props: { label, hint, disabled },
}: GuiColorMessage) {
  const { setValue } = useGuiComponent();
  const alpha = value.length === 4;
  // What Python declared the row with, which the reset restores.
  const initialValue = React.useRef(value);

  const update = (next: GuiColorMessage["value"]) => {
    if (!colorEqual(next, value)) setValue(uuid, next);
  };

  return (
    <GuiInputRow {...{ uuid, hint, label }} disabled={disabled}>
      <ColorRow
        id={uuid}
        value={alpha ? (value as Rgba) : [...value, 255]}
        alpha={alpha}
        label={label ?? "Color"}
        disabled={disabled}
        onReset={
          colorEqual(value, initialValue.current)
            ? null
            : () => update(initialValue.current)
        }
        onValueChange={(rgba) =>
          update(alpha ? rgba : [rgba[0], rgba[1], rgba[2]])
        }
      />
    </GuiInputRow>
  );
}
