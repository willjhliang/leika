import { Collapsible as CollapsiblePrimitive } from "@base-ui/react/collapsible";

import { slotted } from "@/lib/utils";

export const Collapsible = slotted(CollapsiblePrimitive.Root, "collapsible");
export const CollapsibleTrigger = slotted(
  CollapsiblePrimitive.Trigger,
  "collapsible-trigger",
);
export const CollapsibleContent = slotted(
  CollapsiblePrimitive.Panel,
  "collapsible-content",
);
