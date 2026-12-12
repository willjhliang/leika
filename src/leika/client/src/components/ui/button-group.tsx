import { cn, slotted } from "@/lib/utils";

// Joined edges overlap by a pixel, so neighbors share one edge, and a
// focused item is raised (z-10) to draw its ring over them.
export const ButtonGroup = slotted(
  "div",
  "button-group",
  cn(
    "flex w-fit items-stretch *:focus-visible:relative *:focus-visible:z-10 has-[>[data-slot=button-group]]:gap-2 has-[select[aria-hidden=true]:last-child]:[&>[data-slot=select-trigger]:last-of-type]:rounded-r-lg [&>[data-slot=select-trigger]:not([class*='w-'])]:w-fit [&>input]:flex-1",
    "*:data-slot:rounded-r-none [&>[data-slot]:not(:has(~[data-slot]))]:rounded-r-lg! [&>[data-slot]~[data-slot]]:-ml-px [&>[data-slot]~[data-slot]]:rounded-l-none",
  ),
  { role: "group" },
);
