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
import { POPOUT_WIDTH_CLASS } from "../ControlPanel/controlWidth";
import { useGuiComponent } from "../ControlPanel/GuiComponentContext";
import { useViewer } from "../ViewerContext";
import type { GuiFolderMessage, GuiFormMessage } from "../WebsocketMessages";
import { GuiButtonRow } from "./common";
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
        <PopoverTrigger
          render={
            <Button
              id={uuid}
              variant="outline"
              className="w-full"
              disabled={isEmpty}
              data-leika-button
              data-leika-button-color="default"
              {...{ [`data-leika-${kind}-trigger`]: true }}
            />
          }
        >
          {icon}
          <HoverScrollText>{triggerText}</HoverScrollText>
        </PopoverTrigger>
      </GuiButtonRow>
      <PopoverContent
        align="end"
        className={POPOUT_WIDTH_CLASS}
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
  const [opened, setOpened] = React.useState(expandByDefault);
  if (label === null) return <GuiContainer containerUuid={uuid} unwrapped />;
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
  // A sidebar section in Rex's manner: a quiet heading over its rows, whose
  // chevron stays hidden until hovered or focused (or on screens without
  // hover), a step quieter when nested. It reaches 4px past the column, and
  // its contents step back in, so the clip of the opening animation spares
  // raised edges and focus rings.
  return (
    <Accordion
      value={opened && !isEmpty ? [uuid] : []}
      onValueChange={(next) => setOpened(next.includes(uuid))}
      className="-mx-1 w-auto pt-3 in-data-leika-section-contents:pt-1"
      data-leika-section="folder"
    >
      <AccordionItem value={uuid} disabled={isEmpty}>
        <AccordionTrigger
          data-leika-section-trigger
          className={[
            "min-w-0 items-center px-1 py-1 text-xs text-muted-foreground hover:text-foreground hover:no-underline",
            "in-data-leika-section-contents:font-normal",
            "**:data-[slot=accordion-trigger-icon]:transition-opacity",
            "[@media(hover:hover)]:**:data-[slot=accordion-trigger-icon]:opacity-0",
            "hover:**:data-[slot=accordion-trigger-icon]:opacity-100",
            "focus-visible:**:data-[slot=accordion-trigger-icon]:opacity-100",
          ].join(" ")}
        >
          <HoverScrollText>{label}</HoverScrollText>
        </AccordionTrigger>
        {/* The top padding also keeps a first row's slider knob and focus
            ring clear of the clip. */}
        <AccordionContent
          data-leika-section-contents
          className="px-1 pt-1.5 pb-1"
        >
          <GuiContainer containerUuid={uuid} />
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

  if (mini)
    return (
      <form className="flex min-w-0 items-center gap-1" onSubmit={submit}>
        <div className="min-w-0 flex-1">
          <GuiContainer containerUuid={uuid} unwrapped />
        </div>
        {/* Sized and placed like a color row's reset: a small square acting
            on the control beside it. */}
        <Button
          type="submit"
          variant="outline"
          size="icon-xs"
          className="shrink-0"
          aria-label="Send"
          title="Send"
          data-leika-form-send
        >
          <SendIcon />
        </Button>
      </form>
    );
  return (
    <GuiPopout
      uuid={uuid}
      label={label}
      kind="form"
      icon={<ClipboardPen data-icon="inline-start" />}
      description="Fill in the fields, then submit them together."
      closedBy={submits}
    >
      <form className="flex w-full min-w-0 flex-col gap-2" onSubmit={submit}>
        <GuiContainer containerUuid={uuid} unwrapped />
        {/* Set below the fields; opposite moves, so parted, with the accent
            on Submit alone. */}
        <div className="mt-2 flex w-full min-w-0 gap-1" data-leika-form-actions>
          <Button
            type="button"
            variant="outline"
            className="min-w-fit flex-1"
            data-leika-button
            onClick={() => send("GuiFormResetMessage")}
          >
            Reset
          </Button>
          <Button type="submit" className="min-w-fit flex-1" data-leika-button>
            Submit
          </Button>
        </div>
      </form>
    </GuiPopout>
  );
}
