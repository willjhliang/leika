import * as React from "react";
import { HoverScrollText } from "./HoverScrollText";

import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";

/** A folder's collapsible chrome, drawn as a sidebar section in the manner of
 * Rex's "Working" and "Done": a quiet label over its rows, with no card or
 * rule around them, and clear space above it to say where one section ends
 * and the next begins. The collapse chevron is furniture, so it stays out of
 * sight until the pointer or the keys are on the heading -- except on a
 * screen without hover, where nothing would ever bring it out.
 *
 * A section inside another is a step quieter: regular weight rather than
 * medium, and closer to the rows above it, so the outer heading still reads
 * as the one that divides the panel. */
export function GuiSection({
  uuid,
  label,
  expandByDefault,
  isEmpty,
  children,
}: {
  uuid: string;
  label: string;
  expandByDefault: boolean;
  isEmpty: boolean;
  children: React.ReactNode;
}) {
  const [opened, setOpened] = React.useState(expandByDefault);
  return (
    <Accordion
      value={opened && !isEmpty ? [uuid] : []}
      onValueChange={(next) => setOpened(next.includes(uuid))}
      // The section reaches a step past the column on either side, and its
      // header and rows step back in by the same amount. Its contents clip
      // while they animate open, and a raised control's edge and a focused
      // field's ring are drawn OUTSIDE the box -- so a full-width row cut
      // against the clip lost both sides of them. The step is the room they
      // are drawn in.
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
        {/* The top padding is clearance as well as rhythm. A slider's knob is
            drawn 5px above the 4px track it is centred on, and a focused
            field's ring 3px outside its edge; as the first row, either sat
            flush against the clip and lost its top. */}
        <AccordionContent
          data-leika-section-contents
          className="px-1 pt-1.5 pb-1"
        >
          {children}
        </AccordionContent>
      </AccordionItem>
    </Accordion>
  );
}
