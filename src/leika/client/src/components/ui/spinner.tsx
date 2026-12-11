import { Loader2Icon } from "lucide-react";

import { slotted } from "@/lib/utils";

export const Spinner = slotted(Loader2Icon, "spinner", "size-4 animate-spin", {
  role: "status",
  "aria-label": "Loading",
});
