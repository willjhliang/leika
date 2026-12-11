import { ChevronDownIcon, ChevronUpIcon } from "lucide-react";

import { Button } from "../components/ui/button";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "../components/ui/collapsible";
import { cn } from "../lib/utils";
import { ControlPanelContents, PanelHeader } from "./ControlPanel";
import { useControlPanel } from "./controlPanelLayout";

/** The phone's control panel: a sheet raised over the canvas, folding with
 * the desktop panel's collapsed state. */
export default function BottomPanel() {
  const panel = useControlPanel();
  const expanded = !panel.store((layout) => layout.collapsed);
  const label = expanded ? "Collapse controls" : "Expand controls";
  return (
    <div
      className={cn(
        "fixed right-0 bottom-0 z-10 flex w-full max-w-80 flex-col rounded-t-xl bg-card text-sm text-card-foreground shadow-(--leika-shadow-floating) [--leika-panel-surface:var(--card)]",
        expanded && "h-[60vh]",
      )}
      data-leika-bottom-panel
    >
      <Collapsible
        open={expanded}
        onOpenChange={(open) => panel.save({ collapsed: !open })}
        className="contents"
      >
        {/* The header holds buttons of its own, so it sits beside the fold
            button rather than inside it. */}
        <div className="flex h-10 shrink-0 items-center gap-1 px-3">
          <PanelHeader />
          <CollapsibleTrigger
            render={
              <Button
                type="button"
                variant="ghost"
                size="icon-xs"
                aria-label={label}
                title={label}
                data-leika-bottom-panel-handle
              />
            }
          >
            {expanded ? (
              <ChevronDownIcon className="size-3.5" />
            ) : (
              <ChevronUpIcon className="size-3.5" />
            )}
          </CollapsibleTrigger>
        </div>
        <CollapsibleContent className="flex min-h-0 flex-1 flex-col">
          <div
            className="min-h-0 flex-1 overflow-y-auto px-3 pt-1 pb-3"
            data-leika-panel-body
          >
            <ControlPanelContents />
          </div>
        </CollapsibleContent>
      </Collapsible>
    </div>
  );
}
