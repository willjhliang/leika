import { CommandIcon } from "lucide-react";

import { commandPalette } from "../commandHotkeys";
import { HoverScrollText } from "../components/HoverScrollText";
import { Button } from "../components/ui/button";
import { isMac } from "../utils/platform";
import { useViewer } from "../ViewerContext";
import GeneratedGuiContainer from "./Generated";
import {
  pageGuiRoot,
  selectedPageGuiRoot,
  useSelectedPageCommands,
} from "./GuiState";
import { ConnectionBadge, SettingsButton } from "./PanelPopouts";

/** Every page's generated GUI, with only the selected page's shown. The
 * others stay mounted, so a page switch keeps folders, tabs and half-typed
 * fields as they were. */
export function ControlPanelContents() {
  const { useViewport } = useViewer();
  const pageOrder = useViewport((state) => state.pageOrder);
  const selected = useViewport(selectedPageGuiRoot);
  return (
    <div data-leika-generated-gui>
      {pageOrder.map((pageId) => (
        <div key={pageId} hidden={pageGuiRoot(pageId) !== selected}>
          <GeneratedGuiContainer containerUuid={pageGuiRoot(pageId)} />
        </div>
      ))}
    </div>
  );
}

/** The header row of both panel chromes: the page's name while it is the
 * only page (with more, the page tabs name them), then the connection badge
 * and the icon buttons at the far end. Popouts align to its end. */
export function PanelHeader() {
  const name = useViewer().useViewport((state) =>
    state.pageOrder.length === 1
      ? (state.pages[state.pageOrder[0]]?.name ?? null)
      : null,
  );
  const hasCommands = Object.keys(useSelectedPageCommands()).length > 0;
  return (
    <div
      className="flex min-w-0 flex-1 items-center gap-1 self-stretch"
      data-leika-panel-header
    >
      {name !== null && (
        <HoverScrollText
          className="min-w-0 shrink text-sm font-medium text-foreground"
          data-leika-page-title
        >
          {name}
        </HoverScrollText>
      )}
      {/* Title-bar surface, so dragging and folding the panel need no aim. */}
      <span
        className="min-w-2 flex-1 self-stretch"
        aria-hidden="true"
        data-leika-panel-drag-space
      />
      <ConnectionBadge />
      {hasCommands && (
        <Button
          variant="ghost"
          size="icon-xs"
          aria-label="Command palette"
          title={`Command palette (${isMac ? "⌘K" : "Ctrl+K"})`}
          // The header drags and folds the panel from `pointerdown`.
          onPointerDown={(event) => event.stopPropagation()}
          onClick={commandPalette.open}
          data-leika-command-palette-trigger
        >
          <CommandIcon className="size-3.5" />
        </Button>
      )}
      <SettingsButton />
    </div>
  );
}
