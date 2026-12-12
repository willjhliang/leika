import { ChevronDownIcon, ChevronUpIcon } from "lucide-react";

import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "../components/ui/collapsible";
import { cn } from "../lib/utils";
import { ControlPanelContents, PanelHeader } from "./ControlPanel";
import { useControlPanel } from "./controlPanelLayout";
import { HeaderIconButton } from "./PanelPopouts";

/** The phone's control panel: a sheet raised over the canvas, folding to its
 * header with the desktop panel's collapsed state. */
export default function BottomPanel() {
  const panel = useControlPanel();
  const expanded = !panel.store((layout) => layout.collapsed);
  const label = expanded ? "Collapse controls" : "Expand controls";
  const Chevron = expanded ? ChevronDownIcon : ChevronUpIcon;
  return (
    <div
      className={cn(
        "fixed right-0 bottom-0 z-10 flex w-full max-w-80 flex-col rounded-t-(--leika-panel-radius) bg-card text-sm text-card-foreground shadow-(--leika-shadow-floating) [--leika-panel-surface:var(--card)]",
        expanded && "h-[60vh]",
      )}
      data-leika-bottom-panel
    >
      <Collapsible
        open={expanded}
        onOpenChange={(open) => panel.save({ collapsed: !open })}
        className="contents"
      >
        {/* The header holds buttons of its own, so the fold button is the
            last of them rather than the header itself. */}
        <div className="flex shrink-0 items-center p-3">
          <PanelHeader>
            <CollapsibleTrigger
              render={
                <HeaderIconButton
                  aria-label={label}
                  title={label}
                  data-leika-bottom-panel-handle
                />
              }
            >
              <Chevron />
            </CollapsibleTrigger>
          </PanelHeader>
        </div>
        <CollapsibleContent className="flex min-h-0 flex-1 flex-col">
          <div
            className="min-h-0 flex-1 overflow-y-auto px-3 pb-3"
            data-leika-panel-body
          >
            <ControlPanelContents />
          </div>
        </CollapsibleContent>
      </Collapsible>
    </div>
  );
}
