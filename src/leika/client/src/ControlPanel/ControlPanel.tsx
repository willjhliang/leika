import { CommandIcon } from "lucide-react";
import React from "react";

import { commandPalette } from "../CommandPaletteController";
import { HoverScrollText } from "../components/HoverScrollText";
import { Button } from "../components/ui/button";
import { isMac } from "../utils/platform";
import { useViewer } from "../ViewerContext";
import BottomPanel from "./BottomPanel";
import { ConnectionBadge } from "./ConnectionPane";
import GeneratedGuiContainer from "./Generated";
import { ROOT_GUI_CONTAINER_ID } from "./guiConstants";
import { SettingsButton } from "./SettingsPane";

const MemoizedGeneratedGuiContainer = React.memo(GeneratedGuiContainer);

/** The page's name, while it is the only page. With more than one, the page
 * tabs across the canvas name them all, and the header has no title. */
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

/** Opens the command palette, while there are commands for it to show. */
function CommandPaletteButton() {
  const hasCommands = useViewer().useGui(
    (state) => Object.keys(state.commands).length > 0,
  );
  if (!hasCommands) return null;
  return (
    <Button
      variant="ghost"
      size="icon-xs"
      aria-label="Command palette"
      title={`Command palette (${isMac ? "⌘K" : "Ctrl+K"})`}
      // The header drags and folds the panel from `pointerdown`; this press
      // is the button's alone.
      onPointerDown={(event) => event.stopPropagation()}
      onClick={() => commandPalette.open()}
      data-leika-command-palette-trigger
    >
      <CommandIcon className="size-3.5" />
    </Button>
  );
}

/** The control panel's body: the app's generated GUI. Shared by both panel
 * chromes (the phone's bottom sheet and the desktop ControlPanelFrame), which
 * each hide it while collapsed. The browser's own settings are not in here:
 * they open in a popout off the header. */
export function ControlPanelContents() {
  return (
    <div data-leika-generated-gui>
      <MemoizedGeneratedGuiContainer containerUuid={ROOT_GUI_CONTAINER_ID} />
    </div>
  );
}

/** The phone's control panel: a bottom sheet. Desktop uses ControlPanelFrame;
 * App renders this only in the mobile view. */
export default function ControlPanel() {
  return (
    <BottomPanel>
      <BottomPanel.Handle>
        <PanelHeader />
      </BottomPanel.Handle>
      <BottomPanel.Contents>
        <ControlPanelContents />
      </BottomPanel.Contents>
    </BottomPanel>
  );
}

/** The panel header's contents, in the manner of a Rex sidebar's title row:
 * the page's name when there is only one, then the connection status and the
 * header's icon buttons at the far end. The space between them belongs to the
 * chrome around the header -- on the desktop, the handle that drags and folds
 * the panel. */
export function PanelHeader() {
  return (
    <div
      className="flex min-w-0 flex-1 items-center gap-1 self-stretch"
      // What the settings and connection popouts align to, so they line up
      // with the panel's edge rather than with whichever button opened them.
      data-leika-panel-header
    >
      <PageTitle />
      {/* A deliberate patch of title-bar surface, so moving and folding the
          panel never asks for aim between glyphs. */}
      <span
        className="min-w-2 flex-1 self-stretch"
        aria-hidden="true"
        data-leika-panel-drag-space
      />
      {/* The badge is a button onto what the connection is doing, in the one
          place a reader looks whether or not the panel is collapsed. */}
      <ConnectionBadge />
      <CommandPaletteButton />
      <SettingsButton />
    </div>
  );
}
