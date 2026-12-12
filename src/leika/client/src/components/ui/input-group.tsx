import { FIELD_SURFACE } from "@/components/ui/surface";
import { cn, slotted } from "@/lib/utils";

// The group, not the control inside it, shows focus.
export const InputGroup = slotted(
  "div",
  "input-group",
  cn(
    "group/input-group relative flex h-8 w-full min-w-0 items-center rounded-lg transition-colors outline-none has-disabled:opacity-50 has-[[data-slot=input-group-control]:focus-visible]:focus-ring has-[[data-slot][aria-invalid=true]]:border-destructive has-[>[data-align=inline-start]]:[&>input]:pl-1.5",
    FIELD_SURFACE,
  ),
  { role: "group" },
);
