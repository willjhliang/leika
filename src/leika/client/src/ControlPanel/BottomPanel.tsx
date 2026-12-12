import { ChevronDownIcon, ChevronUpIcon } from "lucide-react";
import React from "react";

import { ControlPanelContents, PanelHeader } from "./ControlPanel";
import { useControlPanel, useSheetHeight } from "./controlPanelLayout";
import { useSelectedPageHasGui } from "./GuiState";
import { HeaderIconButton } from "./PanelPopouts";

/** The phone's control panel: a sheet raised over the canvas, folding to its
 * header with the desktop panel's collapsed state. */
export default function BottomPanel() {
  const panel = useControlPanel();
  const expanded = !panel.store((layout) => layout.collapsed);
  const hasGui = useSelectedPageHasGui();
  const height = useSheetHeight();
  const bodyId = React.useId();
  const label = expanded ? "Collapse controls" : "Expand controls";
  const Chevron = expanded ? ChevronDownIcon : ChevronUpIcon;
  return (
    <aside
      aria-label="Controls"
      className="fixed right-0 bottom-0 z-10 flex w-full max-w-80 flex-col rounded-t-(--leika-panel-radius) panel-surface-card text-sm text-card-foreground shadow-(--leika-shadow-floating)"
      style={{ height }}
      data-leika-bottom-panel
    >
      {/* The header holds buttons of its own, so the fold button is the last
          of them rather than the header itself. */}
      <div className="flex h-(--leika-panel-header) shrink-0 items-center p-3">
        <PanelHeader>
          {hasGui && (
            <HeaderIconButton
              aria-label={label}
              hint={label}
              aria-expanded={expanded}
              aria-controls={bodyId}
              onClick={() => panel.save({ collapsed: expanded })}
              data-leika-bottom-panel-handle
            >
              <Chevron />
            </HeaderIconButton>
          )}
        </PanelHeader>
      </div>
      {/* Hidden rather than unmounted, so half-typed values survive a fold,
          as on the desktop panel. */}
      <div
        id={bodyId}
        hidden={!hasGui || !expanded}
        className="min-h-0 flex-1 overflow-x-hidden overflow-y-auto overscroll-contain px-3 pb-3"
        data-leika-panel-body
      >
        <ControlPanelContents />
      </div>
    </aside>
  );
}
