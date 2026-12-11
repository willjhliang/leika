import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { useGuiComponent } from "../ControlPanel/GuiComponentContext";
import { GuiButtonGroupMessage } from "../WebsocketMessages";
import { ButtonLabel, GuiInputRow } from "./common";
import { GroupRun } from "./GroupRun";
import { runsOf } from "./groupRuns";
import { BUTTON_SEGMENT_CLASSES, SEGMENT_CLASS } from "./segmentedStyles";

/** A row of buttons.
 *
 * Buttons, not toggles: nothing here is "on". The group's value is the option
 * last pressed, which Python reads and acts on -- pressing the same one twice
 * is two presses, not a no-op -- so there is no selected state to draw. Each
 * option wears its own colorway, exactly as if it were an `add_button` of its
 * own; a row that names one role for all of them arrives as that role repeated.
 *
 * Each joined run of two or more is a segmented track inside the row, and the
 * row puts the gaps between the runs. A button parted from both neighbours is
 * drawn exactly as `add_button` draws it alone: a track around one button
 * would make it a different-looking thing for no reason.
 */
export default function ButtonGroupComponent({
  uuid,
  props: { hint, label, disabled, options, color, merge },
}: GuiButtonGroupMessage) {
  const { setValue } = useGuiComponent();
  const runs = runsOf(options, merge);
  return (
    <GuiInputRow
      {...{ uuid, hint, label, disabled }}
      // No `htmlFor`: the row names a set of buttons, not one control, and a
      // label tied to a button would fire it when clicked.
      associateLabel={false}
    >
      <div
        role="group"
        id={uuid}
        // Unlabelled, the group goes unnamed rather than inventing a name:
        // every option is a button that reads out its own text.
        aria-label={label ?? undefined}
        // Options keep their own width and share what is left over; past the
        // width of the row they wrap onto another line. Scrolling was the
        // earlier answer, and it hid an option behind an edge with no
        // scrollbar to say so -- a button whose words are cut in half is not a
        // button anyone can read. The step between parted runs is the panel's
        // own 4px, the same one the toggles use. A plain group rather than
        // shadcn's ButtonGroup, which would square off and overlap the edges
        // of a parted button standing in it.
        className="flex w-full min-w-0 flex-wrap gap-1"
        data-leika-button-group
      >
        {/* A track per joined run, whose segments have no borders to
            join. */}
        {runs.map((run) => {
          const button = (option: number, segment: boolean) => (
            <Button
              key={options[option]}
              // See Button: our "default" is shadcn's `outline`.
              variant={
                color[option] === "inverse"
                  ? "default"
                  : segment
                    ? "ghost"
                    : "outline"
              }
              className={cn(
                "min-w-0 max-w-full flex-auto",
                segment && [
                  SEGMENT_CLASS,
                  BUTTON_SEGMENT_CLASSES[color[option]],
                ],
              )}
              disabled={disabled}
              data-leika-button
              data-leika-button-color={color[option]}
              onClick={() => setValue(uuid, options[option])}
            >
              <ButtonLabel>{options[option]}</ButtonLabel>
            </Button>
          );
          return run.length === 1 ? (
            button(run[0], false)
          ) : (
            <GroupRun key={options[run[0]]}>
              {run.map((option) => button(option, true))}
            </GroupRun>
          );
        })}
      </div>
    </GuiInputRow>
  );
}
