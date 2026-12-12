import * as React from "react";

import { Separator } from "@/components/ui/separator";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { cn } from "@/lib/utils";
import { useGuiComponent } from "../ControlPanel/GuiComponentContext";
import type {
  GuiButtonGroupMessage,
  GuiToggleGroupMessage,
} from "../WebsocketMessages";
import { GuiButton, GuiInputRow } from "./common";
import { HoverScrollText } from "./HoverScrollText";
import {
  itemSetting,
  RUN_CLASS,
  RUN_ITEM_CLASS,
  runsOf,
  TOGGLE_CLASSES,
  useRunPlacement,
} from "./groupRuns";

/** One run of joined controls; `children` gets each control's placement
 * classes by its index in the run. */
function GroupRun({
  count,
  children,
}: {
  /** How many controls the run holds; separators do not count. */
  count: number;
  children: (placement: (index: number) => string) => React.ReactNode;
}) {
  const run = React.useRef<HTMLDivElement>(null);
  const placement = useRunPlacement(run, count);
  return (
    <div ref={run} className={RUN_CLASS} data-leika-group-run>
      {children(placement)}
    </div>
  );
}

/** A row of buttons. Nothing is selected: the value is the option last
 * pressed, and pressing it again is another press. Each joined run is one
 * block, and the row puts the gaps between runs. The row's label names the
 * row; unlabeled, every button reads its own text. */
export default function ButtonGroupComponent({
  uuid,
  props: { hint, label, disabled, options, color: colors, merge },
}: GuiButtonGroupMessage) {
  const { messageSender } = useGuiComponent();
  const color = (index: number) => itemSetting(colors, index);
  return (
    <GuiInputRow {...{ uuid, hint, label, disabled }} associateLabel={false}>
      {/* Wraps rather than scrolls, so no option hides behind an edge. */}
      <div
        id={uuid}
        className="flex w-full min-w-0 flex-wrap gap-1"
        data-leika-button-group
      >
        {runsOf(options, merge).map((run) => (
          <GroupRun key={options[run[0]]} count={run.length}>
            {(placement) =>
              run.map((index, place) => (
                <React.Fragment key={options[index]}>
                  {/* Filled buttons edge to edge would read as one bar, so a
                      joined pair of them is divided by a hairline. */}
                  {place > 0 &&
                    color(index) === "inverse" &&
                    color(run[place - 1]) === "inverse" && (
                      <Separator
                        orientation="vertical"
                        className="relative my-px h-auto bg-primary-foreground/25"
                      />
                    )}
                  <GuiButton
                    color={color(index)}
                    className={cn(RUN_ITEM_CLASS, placement(place))}
                    disabled={disabled}
                    // A press, as a button's: not coalesced, so presses
                    // inside one send interval are each sent, and with no
                    // local value, since the row never shows one.
                    onClick={() =>
                      messageSender(
                        {
                          type: "GuiUpdateMessage",
                          uuid,
                          updates: { value: options[index] },
                        },
                        { coalesce: false },
                      )
                    }
                  >
                    <HoverScrollText>{options[index]}</HoverScrollText>
                  </GuiButton>
                </React.Fragment>
              ))
            }
          </GroupRun>
        ))}
      </div>
    </GuiInputRow>
  );
}

/** A row of toggles: one ToggleGroup, so a single choice spans every run,
 * with each joined run drawn as one block. */
export function ToggleGroupComponent({
  uuid,
  value,
  props: {
    hint,
    label,
    disabled,
    options,
    color: colors,
    multiple,
    required,
    merge,
  },
}: GuiToggleGroupMessage) {
  const { setValue } = useGuiComponent();
  const color = (index: number) => itemSetting(colors, index);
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
        className="w-full min-w-0 flex-wrap justify-start gap-1"
      >
        {runsOf(options, merge).map((run) => (
          <GroupRun key={options[run[0]]} count={run.length}>
            {(placement) =>
              run.map((index, place) => (
                <ToggleGroupItem
                  key={options[index]}
                  value={options[index]}
                  className={cn(
                    RUN_ITEM_CLASS,
                    "px-2",
                    TOGGLE_CLASSES[color(index)],
                    placement(place),
                    // Filled toggles have no border to share, so a joined
                    // pair is parted by a line of the panel's surface.
                    place > 0 &&
                      color(index) === "inverse" &&
                      color(run[place - 1]) === "inverse" &&
                      "border-l-(--leika-panel-surface)",
                  )}
                  data-leika-toggle
                  data-leika-button-color={color(index)}
                >
                  <HoverScrollText>{options[index]}</HoverScrollText>
                </ToggleGroupItem>
              ))
            }
          </GroupRun>
        ))}
      </ToggleGroup>
    </GuiInputRow>
  );
}
