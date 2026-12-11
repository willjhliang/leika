import { CommandIcon } from "lucide-react";

import { commandPalette } from "../CommandPaletteController";
import { HoverScrollText } from "../components/HoverScrollText";
import { Button } from "../components/ui/button";
import { isMac } from "../utils/platform";
import { useViewer } from "../ViewerContext";
import { ConnectionBadge } from "./ConnectionPane";
import GeneratedGuiContainer from "./Generated";
import {
  pageGuiRoot,
  useSelectedPageCommands,
  useSelectedPageGuiRoot,
} from "./pageGui";
import { SettingsButton } from "./SettingsPane";

/** The page's name while it is the only page; with more, the page tabs name
 * them all. */
function PageTitle() {
  const name = useViewer().useViewport((state) =>
    state.pageOrder.length === 1
      ? (state.pages[state.pageOrder[0]]?.name ?? null)
      : null,
  );
  if (name === null) return null;
  return (
    <HoverScrollText
      className="min-w-0 shrink text-sm font-medium text-foreground"
      data-leika-page-title
    >
      {name}
    </HoverScrollText>
  );
}

function CommandPaletteButton() {
  const hasCommands = Object.keys(useSelectedPageCommands()).length > 0;
  if (!hasCommands) return null;
  return (
    <Button
      variant="ghost"
      size="icon-xs"
      aria-label="Command palette"
      title={`Command palette (${isMac ? "⌘K" : "Ctrl+K"})`}
      // The header drags and folds the panel from `pointerdown`.
      onPointerDown={(event) => event.stopPropagation()}
      onClick={() => commandPalette.open()}
      data-leika-command-palette-trigger
    >
      <CommandIcon className="size-3.5" />
    </Button>
  );
}

/** Every page's generated GUI, with only the selected page's shown. The
 * others stay mounted, so a page switch keeps folders, tabs and half-typed
 * fields as they were. */
export function ControlPanelContents() {
  const pageOrder = useViewer().useViewport((state) => state.pageOrder);
  const selected = useSelectedPageGuiRoot();
  return (
    <div data-leika-generated-gui>
      {pageOrder.map((pageId) => {
        const root = pageGuiRoot(pageId);
        return (
          <div key={pageId} hidden={root !== selected}>
            <GeneratedGuiContainer containerUuid={root} />
          </div>
        );
      })}
    </div>
  );
}

/** The header row of both panel chromes: the page's name, then the
 * connection badge and the icon buttons at the far end. */
export function PanelHeader() {
  return (
    <div
      className="flex min-w-0 flex-1 items-center gap-1 self-stretch"
      // What the header popouts align to, so they line up with the panel's
      // edge rather than with the button that opened them.
      data-leika-panel-header
    >
      <PageTitle />
      {/* Title-bar surface, so dragging and folding the panel need no aim. */}
      <span
        className="min-w-2 flex-1 self-stretch"
        aria-hidden="true"
        data-leika-panel-drag-space
      />
      <ConnectionBadge />
      <CommandPaletteButton />
      <SettingsButton />
    </div>
  );
}
