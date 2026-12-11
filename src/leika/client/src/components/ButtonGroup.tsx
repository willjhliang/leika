import * as React from "react";

import { Button } from "@/components/ui/button";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { cn } from "@/lib/utils";
import { useGuiComponent } from "../ControlPanel/GuiComponentContext";
import type {
  GuiButtonGroupMessage,
  GuiToggleGroupMessage,
} from "../WebsocketMessages";
import { GuiInputRow } from "./common";
import { HoverScrollText } from "./HoverScrollText";
import {
  BUTTON_SEGMENT_CLASSES,
  runsOf,
  SEGMENT_CLASS,
  SEGMENT_TRACK_CLASS,
  TOGGLE_SEGMENT_CLASSES,
} from "./segmentedStyles";

/** One run of joined controls: a segmented track holding them. */
function GroupRun({ children }: { children: React.ReactNode }) {
  return (
    <div className={SEGMENT_TRACK_CLASS} data-leika-group-run>
      {children}
    </div>
  );
}

/** A row of buttons. Nothing is selected: the value is the option last
 * pressed, and pressing it again is another press. A joined run is a
 * segmented track; a button standing alone is drawn as `add_button` draws it.
 * Unlabelled, the group goes unnamed: every button reads its own text. */
export default function ButtonGroupComponent({
  uuid,
  props: { hint, label, disabled, options, color, merge },
}: GuiButtonGroupMessage) {
  const { setValue } = useGuiComponent();
  const button = (index: number, segment: boolean) => (
    <Button
      key={options[index]}
      // Our "default" is the outlined button; shadcn's `default` is filled.
      variant={
        color[index] === "inverse" ? "default" : segment ? "ghost" : "outline"
      }
      className={cn(
        "min-w-0 max-w-full flex-auto",
        segment && [SEGMENT_CLASS, BUTTON_SEGMENT_CLASSES[color[index]]],
      )}
      disabled={disabled}
      data-leika-button
      data-leika-button-color={color[index]}
      onClick={() => setValue(uuid, options[index])}
    >
      <HoverScrollText>{options[index]}</HoverScrollText>
    </Button>
  );
  return (
    <GuiInputRow {...{ uuid, hint, label, disabled }} associateLabel={false}>
      {/* Wraps rather than scrolls, so no option hides behind an edge. A
          plain group: shadcn's ButtonGroup would square off a lone button. */}
      <div
        role="group"
        id={uuid}
        aria-label={label ?? undefined}
        className="flex w-full min-w-0 flex-wrap gap-1"
        data-leika-button-group
      >
        {runsOf(options, merge).map((run) =>
          run.length === 1 ? (
            button(run[0], false)
          ) : (
            <GroupRun key={options[run[0]]}>
              {run.map((index) => button(index, true))}
            </GroupRun>
          ),
        )}
      </div>
    </GuiInputRow>
  );
}

/** A row of toggles: one ToggleGroup, so a single choice spans every run,
 * with each joined run drawn as a track. */
export function ToggleGroupComponent({
  uuid,
  value,
  props: { hint, label, disabled, options, color, multiple, required, merge },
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
        aria-label={label ?? undefined}
        // Any spacing but zero keeps the items from squaring off to join.
        spacing={1}
        className="w-full min-w-0 flex-wrap justify-start gap-1"
        data-leika-toggle-group
      >
        {runsOf(options, merge).map((run) => (
          <GroupRun key={options[run[0]]}>
            {run.map((index) => (
              <ToggleGroupItem
                key={options[index]}
                value={options[index]}
                className={cn(
                  SEGMENT_CLASS,
                  TOGGLE_SEGMENT_CLASSES[color[index]],
                )}
                data-leika-toggle
                data-leika-button-color={color[index]}
              >
                <HoverScrollText>{options[index]}</HoverScrollText>
              </ToggleGroupItem>
            ))}
          </GroupRun>
        ))}
      </ToggleGroup>
    </GuiInputRow>
  );
}
