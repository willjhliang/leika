import { Tabs as TabsPrimitive } from "@base-ui/react/tabs";

import { FOCUS_RING, SEGMENT_LABEL } from "@/components/ui/surface";
import { cn, slotted } from "@/lib/utils";

export const Tabs = slotted(
  TabsPrimitive.Root,
  "tabs",
  "group/tabs flex gap-2 data-horizontal:flex-col",
);

// Rex's tab bar: the tabs sit in a well, inset 3px, and the active one is
// raised out of it.
export const TabsList = slotted(
  TabsPrimitive.List,
  "tabs-list",
  "group/tabs-list inline-flex w-fit items-center justify-center gap-0.5 rounded-lg bg-(--leika-well) p-[3px] text-muted-foreground group-data-horizontal/tabs:h-8 group-data-vertical/tabs:h-fit group-data-vertical/tabs:flex-col",
);

export const TabsTrigger = slotted(
  TabsPrimitive.Tab,
  "tabs-trigger",
  cn(
    "relative inline-flex h-[calc(100%-1px)] flex-1 items-center justify-center gap-1.5 rounded-[calc(var(--radius)-3px)] border border-transparent px-1.5 py-0.5 text-sm font-medium whitespace-nowrap transition-[color,background-color,box-shadow] group-data-vertical/tabs:w-full group-data-vertical/tabs:justify-start disabled:pointer-events-none disabled:opacity-50 has-data-[icon=inline-end]:pr-1 has-data-[icon=inline-start]:pl-1 aria-disabled:pointer-events-none aria-disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-3.5",
    SEGMENT_LABEL,
    "aria-selected:bg-(--leika-raised) aria-selected:text-foreground aria-selected:shadow-(--leika-shadow-raised)",
    FOCUS_RING,
  ),
);

export const TabsContent = slotted(
  TabsPrimitive.Panel,
  "tabs-content",
  "flex-1 text-sm outline-none",
);
