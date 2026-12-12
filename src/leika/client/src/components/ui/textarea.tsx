import { slotted } from "@/lib/utils";

// See Input: one text size at every window width, 16px for a finger.
export const Textarea = slotted(
  "textarea",
  "textarea",
  "flex field-sizing-content min-h-16 w-full rounded-lg border border-input bg-transparent px-2.5 py-2 text-sm transition-colors pointer-coarse:text-base outline-none placeholder:text-muted-foreground focus-visible:border-ring disabled:cursor-not-allowed disabled:bg-input/50 disabled:opacity-50 aria-invalid:border-destructive dark:bg-input/30 dark:disabled:bg-input/80 dark:aria-invalid:border-destructive/50",
);
