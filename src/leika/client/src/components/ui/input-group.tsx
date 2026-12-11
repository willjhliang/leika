import { slotted } from "@/lib/utils";

export const InputGroup = slotted(
  "div",
  "input-group",
  "group/input-group relative flex h-8 w-full min-w-0 items-center rounded-lg border border-input transition-colors outline-none in-data-[slot=combobox-content]:focus-within:border-inherit has-disabled:bg-input/50 has-disabled:opacity-50 has-[[data-slot=input-group-control]:focus-visible]:border-ring has-[[data-slot][aria-invalid=true]]:border-destructive dark:bg-input/30 dark:has-disabled:bg-input/80 has-[>[data-align=inline-start]]:[&>input]:pl-1.5",
  { role: "group" },
);
