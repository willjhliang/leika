import { Toggle as TogglePrimitive } from "@base-ui/react/toggle";
import { ToggleGroup as ToggleGroupPrimitive } from "@base-ui/react/toggle-group";

import { FOCUS_RING, SEGMENT, SEGMENT_LABEL } from "@/components/ui/surface";
import { cn } from "@/lib/utils";

export function ToggleGroup({
  className,
  spacing = 2,
  ...props
}: ToggleGroupPrimitive.Props & {
  /** The gap between items, in spacing units. */
  spacing?: number;
}) {
  return (
    <ToggleGroupPrimitive
      data-slot="toggle-group"
      style={{ "--gap": spacing } as React.CSSProperties}
      className={cn(
        "group/toggle-group flex w-fit flex-row items-center gap-[--spacing(var(--gap))]",
        className,
      )}
      {...props}
    />
  );
}

/** A segment of a segmented control (`SEGMENT_TRACK`), 28px so its track is
 * a button's 32px. The caller colors it on. */
export function ToggleGroupItem({
  className,
  ...props
}: TogglePrimitive.Props) {
  return (
    <TogglePrimitive
      data-slot="toggle-group-item"
      className={cn(
        // `relative` is what makes the focused item's `z-10` bite.
        "group/toggle inline-flex h-7 min-w-7 shrink-0 items-center justify-center gap-1 px-2.5 text-sm font-medium whitespace-nowrap transition-[color,background-color,box-shadow] focus:relative focus:z-10 disabled:pointer-events-none disabled:opacity-50 has-data-[icon=inline-end]:pr-2 has-data-[icon=inline-start]:pl-2 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-3.5",
        SEGMENT,
        SEGMENT_LABEL,
        FOCUS_RING,
        className,
      )}
      {...props}
    />
  );
}
