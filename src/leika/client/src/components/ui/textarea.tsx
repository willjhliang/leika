import { FIELD_SURFACE, FOCUS_RING } from "@/components/ui/surface";
import { cn, slotted } from "@/lib/utils";

// See Input: one text size at every window width, 16px for a finger.
export const Textarea = slotted(
  "textarea",
  "textarea",
  cn(
    "flex field-sizing-content min-h-16 w-full rounded-lg px-2.5 py-2 text-sm transition-colors pointer-coarse:text-base placeholder:text-muted-foreground disabled:cursor-not-allowed disabled:opacity-50",
    FIELD_SURFACE,
    FOCUS_RING,
  ),
);
