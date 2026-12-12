import { Switch as SwitchPrimitive } from "@base-ui/react/switch";

import { FOCUS_RING } from "@/components/ui/surface";
import { cn } from "@/lib/utils";

/** A switch: off, a well edged at 3:1 like an unchecked box; on, the
 * accent's fill. Its thumb is raised. */
export function Switch({ className, ...props }: SwitchPrimitive.Root.Props) {
  return (
    <SwitchPrimitive.Root
      data-slot="switch"
      data-size="default"
      className={cn(
        "peer group/switch relative inline-flex shrink-0 items-center rounded-full border transition-[background-color,border-color] after:absolute after:-inset-x-3 after:-inset-y-2 aria-invalid:border-destructive data-[size=default]:h-[18.4px] data-[size=default]:w-[32px] data-checked:border-primary data-checked:bg-primary data-unchecked:border-(--leika-edge) data-unchecked:bg-(--leika-well) data-disabled:cursor-not-allowed data-disabled:opacity-50",
        FOCUS_RING,
        className,
      )}
      {...props}
    >
      <SwitchPrimitive.Thumb
        data-slot="switch-thumb"
        className="pointer-events-none block rounded-full corner-round bg-white shadow-(--leika-shadow-raised) transition-transform group-data-[size=default]/switch:size-4 group-data-[size=default]/switch:data-checked:translate-x-[calc(100%-2px)] dark:data-checked:bg-primary-foreground group-data-[size=default]/switch:data-unchecked:translate-x-0"
      />
    </SwitchPrimitive.Root>
  );
}
