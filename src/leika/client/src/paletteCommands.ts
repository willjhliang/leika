import { useMemo } from "react";

import { useSelectedPageCommands } from "./ControlPanel/GuiState";
import { useViewer } from "./ViewerContext";
import { showsViewportPanes } from "./viewport/ViewportState";
import type { RegisterCommandMessage } from "./WebsocketMessages";

/** One palette entry: a command the selected page registered, or one of
 * Leika's own, with what selecting it or pressing its hotkey runs. */
export interface PaletteCommand {
  /** A registered command's UUID, or a name no UUID takes. */
  id: string;
  props: RegisterCommandMessage["props"];
  run: () => void;
}

const RESET_PANES = {
  label: "Reset panes",
  description: "Return this page's panes to where the program placed them",
  hotkey: null,
  modifier: null,
  disabled: false,
  _icon_html: null,
} satisfies PaletteCommand["props"];

/** What the palette offers: the selected page's commands, then Leika's own
 * Reset panes while the page on screen shows a pane; like zoom, it acts once
 * the connection's replay is complete. With none, the palette, its button and its
 * shortcuts are absent. */
export function usePaletteCommands(): readonly PaletteCommand[] {
  const viewer = useViewer();
  const commands = useSelectedPageCommands();
  const resettable = viewer.useViewport(showsViewportPanes);
  return useMemo(() => {
    const registered = Object.values(commands).map(
      ({ uuid, props }): PaletteCommand => ({
        id: uuid,
        props,
        run: () =>
          viewer.mutable.current.sendMessage({
            type: "CommandTriggerMessage",
            uuid,
          }),
      }),
    );
    if (!resettable) return registered;
    const reset: PaletteCommand = {
      id: "reset-panes",
      props: RESET_PANES,
      run: viewer.viewportActions.resetLayout,
    };
    return [...registered, reset];
  }, [commands, resettable, viewer]);
}
