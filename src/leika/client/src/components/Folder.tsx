import { ClipboardPen, PanelTopOpen, SendIcon } from "lucide-react";
import * as React from "react";

import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";
import { Button } from "@/components/ui/button";
import {
  Popover,
  PopoverContent,
  PopoverDescription,
  PopoverHeader,
  PopoverTitle,
  PopoverTrigger,
} from "@/components/ui/popover";
import { cn } from "@/lib/utils";
import { POPOUT_WIDTH_CLASS } from "../ControlPanel/controlWidth";
import { useGuiComponent } from "../ControlPanel/GuiComponentContext";
import { HEADER_CONTROL_CLASS } from "../ControlPanel/headerControl";
import { useViewer } from "../ViewerContext";
import type { GuiFolderMessage, GuiFormMessage } from "../WebsocketMessages";
import { GuiButton, GuiButtonRow, HintTooltip } from "./common";
import { rememberedFolder, rememberFolder } from "./folderMemory";
import { guiRowStackClassName } from "./guiLabelStyles";
import { HoverScrollText } from "./HoverScrollText";

/** A boolean selector, so adding or reordering the children of a container
 * that already has some renders nothing here. */
function useContainerIsEmpty(containerUuid: string): boolean {
  return useViewer().useGui(
    (state) => state.childrenFromContainerUuid[containerUuid] === undefined,
  );
}

/** A row whose button opens the container in a popout, set apart from the
 * live rows behind it. Disabled, and closed, while the container is empty;
 * also closed whenever `closedBy` changes. */
function GuiPopout({
  uuid,
  label,
  kind,
  icon,
  description,
  closedBy,
  children,
}: {
  uuid: string;
  label: string | null;
  kind: "form" | "popup";
  icon: React.ReactNode;
  description: string;
  closedBy?: number;
  children: React.ReactNode;
}) {
  const isEmpty = useContainerIsEmpty(uuid);
  const [open, setOpen] = React.useState(false);
  React.useEffect(() => setOpen(false), [isEmpty, closedBy]);
  const triggerText = kind === "form" ? "Open form" : "Open popup";
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <GuiButtonRow uuid={uuid} label={label} hint={null}>
        {({ id, ...button }) => (
          // The id goes on the trigger itself: Base UI knows which trigger
          // opened the popout by it, which `aria-expanded` and
          // `data-popup-open` report.
          <PopoverTrigger
            id={id}
            render={
              <GuiButton
                {...button}
                className="w-full"
                disabled={isEmpty}
                {...{ [`data-leika-${kind}-trigger`]: true }}
              />
            }
          >
            {icon}
            <HoverScrollText>{triggerText}</HoverScrollText>
          </PopoverTrigger>
        )}
      </GuiButtonRow>
      {/* Mounted while closed, hidden, as a collapsed folder's rows are, so
          reopening shows its controls as they were. */}
      <PopoverContent
        keepMounted
        align="end"
        // Tabular figures, as in the panel this portal leaves.
        className={cn(POPOUT_WIDTH_CLASS, "tabular-nums")}
        {...{ [`data-leika-${kind}-popover`]: true }}
      >
        <PopoverHeader className="sr-only">
          <PopoverTitle>{label ?? triggerText}</PopoverTitle>
          <PopoverDescription>{description}</PopoverDescription>
        </PopoverHeader>
        {children}
      </PopoverContent>
    </Popover>
  );
}

/** A folder: a collapsible section, a plain group without a label, or with
 * `popup` a row whose children open in a popout. */
export default function FolderComponent({
  uuid,
  props: { label, expand_by_default: expandByDefault, popup },
}: GuiFolderMessage) {
  const { GuiContainer } = useGuiComponent();
  const isEmpty = useContainerIsEmpty(uuid);
  // As the viewer left it, through a page reload; else as Python says.
  const [opened, setOpened] = React.useState(
    () => rememberedFolder(uuid) ?? expandByDefault,
  );
  // Python changing it opens or closes the folder in every open browser,
  // whatever their viewers chose.
  const pythonOpened = React.useRef(expandByDefault);
  React.useEffect(() => {
    if (pythonOpened.current === expandByDefault) return;
    pythonOpened.current = expandByDefault;
    rememberFolder(uuid, null);
    setOpened(expandByDefault);
  }, [uuid, expandByDefault]);
  // A blank label is no label.
  if (!label?.trim()) return <GuiContainer containerUuid={uuid} unwrapped />;
  if (popup)
    return (
      <GuiPopout
        uuid={uuid}
        label={label}
        kind="popup"
        icon={<PanelTopOpen data-icon="inline-start" />}
        description={`Controls in ${label}.`}
      >
        <GuiContainer containerUuid={uuid} />
      </GuiPopout>
    );
  // Header and contents run a step tighter than stock, in the rhythm of the
  // rows they hold.
  return (
    <Accordion
      value={opened && !isEmpty ? [uuid] : []}
      onValueChange={(next) => {
        rememberFolder(uuid, next.includes(uuid));
        setOpened(next.includes(uuid));
      }}
      data-leika-section
    >
      <AccordionItem value={uuid} disabled={isEmpty}>
        {/* A pill of its name and chevron, like the panel header's page
            menu: bare until hovered, and flush with the outline below it, so
            its name, 8px in, lines up with the labels inside. */}
        <AccordionTrigger
          data-leika-section-trigger
          className={cn(
            HEADER_CONTROL_CLASS,
            "my-1 max-w-full min-w-0 flex-none items-center gap-1.5 px-2 py-0 font-normal text-foreground hover:no-underline **:data-[slot=accordion-trigger-icon]:ml-0",
          )}
        >
          <HoverScrollText>{label}</HoverScrollText>
        </AccordionTrigger>
        {/* Outlined like a pane, its rows 8px in. Its padding is clearance
            too: the section clips while it animates, and a first row's slider
            thumb is drawn 4px above its track. Collapsed, it stays mounted
            but hidden, so nested folders and half-typed fields survive and
            nothing reloads on reopening. */}
        <AccordionContent
          keepMounted
          data-leika-section-contents
          className="pb-2"
        >
          <div className="rounded-(--leika-pane-radius) border border-(--leika-hairline) p-2">
            <GuiContainer containerUuid={uuid} />
          </div>
        </AccordionContent>
      </AccordionItem>
    </Accordion>
  );
}

/** A form: fields committed together on submit rather than as they are
 * typed. One field (`mini`) keeps its row and gains a send button; several go
 * in a popout with Reset and Submit. Either way a real submit button, so
 * Enter in a text field sends. */
export function FormComponent({
  uuid,
  props: { label, mini },
}: GuiFormMessage) {
  const { GuiContainer, messageSender } = useGuiComponent();
  // Every submit the server reports closes the popout, Python's
  // `submit_form()` included; counted, so each one is new.
  const submits = useViewer().useGui((state) =>
    state.lastFormSubmit?.uuid === uuid ? state.lastFormSubmit.count : 0,
  );
  const send = (type: "GuiFormSubmitMessage" | "GuiFormResetMessage") =>
    messageSender({ type, uuid }, { coalesce: false });
  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    send("GuiFormSubmitMessage");
  };

  if (mini) return <MiniForm uuid={uuid} onSubmit={submit} />;
  return (
    <GuiPopout
      uuid={uuid}
      label={label}
      kind="form"
      icon={<ClipboardPen data-icon="inline-start" />}
      description="Fill in the fields, then submit them together."
      closedBy={submits}
    >
      <form className={guiRowStackClassName} onSubmit={submit}>
        <GuiContainer containerUuid={uuid} unwrapped />
        {/* Set below the fields; opposite moves, so parted, with the accent
            on Submit alone. */}
        <div className="mt-2 flex w-full min-w-0 gap-1">
          <GuiButton
            type="button"
            className="min-w-fit flex-1"
            onClick={() => send("GuiFormResetMessage")}
          >
            Reset
          </GuiButton>
          <GuiButton type="submit" color="inverse" className="min-w-fit flex-1">
            Submit
          </GuiButton>
        </div>
      </form>
    </GuiPopout>
  );
}

/** A mini form: its one field's row and a send button, shown or hidden with
 * the field and enabled while the field takes input, as the server judges it.
 * The row takes its label column from the stack around the form, so its
 * field starts where its neighbors' do and the button ends where theirs end. */
function MiniForm({
  uuid,
  onSubmit,
}: {
  uuid: string;
  onSubmit: (event: React.FormEvent) => void;
}) {
  const { GuiContainer } = useGuiComponent();
  const viewer = useViewer();
  const fieldUuid = viewer.useGui(
    (state) => state.childrenFromContainerUuid[uuid]?.[0] ?? "",
  );
  const field = viewer.useGuiConfig(fieldUuid)?.props;
  if (field === undefined) return null;
  const takesInput =
    !("disabled" in field && field.disabled) &&
    !("editable" in field && !field.editable);
  const send = "label" in field && field.label ? `Send ${field.label}` : "Send";
  return (
    <form
      hidden={!field.visible}
      className="flex min-w-0 items-center gap-1"
      onSubmit={onSubmit}
    >
      <div className="min-w-0 flex-1">
        <GuiContainer containerUuid={uuid} unwrapped />
      </div>
      {/* A round icon button, like a color row's reset, acting on the
          control beside it. */}
      <HintTooltip hint={send}>
        <Button
          type="submit"
          variant="ghost"
          size="icon-xs"
          className="shrink-0"
          disabled={!takesInput}
          aria-label={send}
          data-leika-form-send
        >
          <SendIcon />
        </Button>
      </HintTooltip>
    </form>
  );
}
