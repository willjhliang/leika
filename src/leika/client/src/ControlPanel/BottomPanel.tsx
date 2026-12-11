import React from "react";
import { ChevronDownIcon, ChevronUpIcon } from "lucide-react";
import { Button } from "../components/ui/button";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "../components/ui/collapsible";
import { cn } from "../lib/utils";
import { useControlPanel } from "./controlPanelLayout";
import { CONTROL_MAX_WIDTH_CLASS } from "./controlWidth";

const BottomPanelContext = React.createContext<null | {
  expanded: boolean;
}>(null);

/** A bottom panel is used to display the controls on mobile devices: a sheet
 * raised over the canvas, the way the desktop panel is when it floats. It
 * folds with the same collapsed state as the desktop panel. */
export default function BottomPanel({
  children,
}: {
  children: string | React.ReactNode;
}) {
  const panel = useControlPanel();
  const expanded = !panel.store((layout) => layout.collapsed);
  return (
    <BottomPanelContext.Provider value={{ expanded }}>
      <div
        className={cn(
          "fixed right-0 bottom-0 z-10 flex w-full flex-col rounded-t-xl bg-card text-sm text-card-foreground shadow-(--leika-shadow-floating) [--leika-panel-surface:var(--card)]",
          CONTROL_MAX_WIDTH_CLASS,
          expanded && "h-[60vh]",
        )}
        data-leika-bottom-panel
      >
        <Collapsible
          open={expanded}
          onOpenChange={(open) => panel.save({ collapsed: !open })}
          className="contents"
        >
          {children}
        </Collapsible>
      </div>
    </BottomPanelContext.Provider>
  );
}

/** The sheet's title row: the panel header, then the button that folds the
 * sheet. The header holds buttons of its own, so it sits beside the fold
 * button rather than inside it. */
BottomPanel.Handle = function BottomPanelHandle({
  children,
}: {
  children: string | React.ReactNode;
}) {
  const panelContext = React.useContext(BottomPanelContext)!;
  const label = panelContext.expanded ? "Collapse controls" : "Expand controls";
  return (
    <div className="flex h-10 shrink-0 items-center gap-1 px-3">
      {children}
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
        {panelContext.expanded ? (
          <ChevronDownIcon className="size-3.5" />
        ) : (
          <ChevronUpIcon className="size-3.5" />
        )}
      </CollapsibleTrigger>
    </div>
  );
};

/** Contents of a panel. */
BottomPanel.Contents = function BottomPanelContents({
  children,
}: {
  children: string | React.ReactNode;
}) {
  return (
    <CollapsibleContent className="flex min-h-0 flex-1 flex-col">
      <div
        className="min-h-0 flex-1 overflow-y-auto px-3 pt-1 pb-3"
        data-leika-panel-body
      >
        {children}
      </div>
    </CollapsibleContent>
  );
};
