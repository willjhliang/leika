import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { cn } from "@/lib/utils";
import { useGuiComponent } from "../ControlPanel/GuiComponentContext";
import { GuiToggleGroupMessage } from "../WebsocketMessages";
import { ButtonLabel, GuiInputRow } from "./common";
import { GroupRun } from "./GroupRun";
import { runsOf } from "./groupRuns";
import { SEGMENT_CLASS, TOGGLE_SEGMENT_CLASSES } from "./segmentedStyles";

/** A row of toggles, laid out like a row of buttons and holding its state:
 * Rex's segmented control, each run of joined toggles one track.
 *
 * One ToggleGroup, never nested: the group is what enforces "one at a time",
 * and a second one per run would give each run a choice of its own, which is
 * not what a row of toggles is. The runs are the tracks inside it, holding no
 * state of their own.
 */
export default function ToggleGroupComponent({
  uuid,
  value,
  props: { hint, label, disabled, options, color, multiple, required, merge },
}: GuiToggleGroupMessage) {
  const { setValue } = useGuiComponent();
  return (
    <GuiInputRow
      {...{ uuid, hint, label, disabled }}
      // No `htmlFor`: the row names a set of toggles, not one control.
      associateLabel={false}
    >
      <ToggleGroup
        id={uuid}
        value={value}
        multiple={multiple}
        disabled={disabled}
        onValueChange={(next) => {
          // A required row refuses the press that would empty it, here rather
          // than by correcting the value afterwards: the group is controlled,
          // so declining to report the change leaves the toggle where it was
          // with nothing sent and nothing to undo.
          if (required && next.length === 0) return;
          // Reported in DECLARATION order, not the order they were clicked, so
          // the value reads the same way the row does -- and so two clients
          // that arrived at the same set of toggles report the same tuple.
          setValue(
            uuid,
            options.filter((option) => next.includes(option)),
          );
        }}
        // Unlabelled, the row goes unnamed rather than inventing a name: every
        // toggle reads out its own text.
        aria-label={label ?? undefined}
        // The step between runs is the gap below, the panel's own 4px; inside
        // a run, the track spaces its segments. Any spacing but zero keeps the
        // stock item from squaring its corners to join its neighbours.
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
                <ButtonLabel>{options[index]}</ButtonLabel>
              </ToggleGroupItem>
            ))}
          </GroupRun>
        ))}
      </ToggleGroup>
    </GuiInputRow>
  );
}
