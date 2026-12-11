import React from "react";

import { useViewer } from "../ViewerContext";
import type { ViewportState } from "../viewport/ViewportState";
import type { GuiState } from "./GuiState";

/** The generated-GUI container that holds a page's top-level controls, and
 * that its commands name. Python derives the same ID from the page's ID. */
export function pageGuiRoot(pageId: string): string {
  return `page:${pageId}`;
}

/** The selected page's GUI root, or null until the page catalog has chosen a
 * page. */
export function selectedPageGuiRoot(
  state: Pick<ViewportState, "activePageId">,
): string | null {
  return state.activePageId === null ? null : pageGuiRoot(state.activePageId);
}

/** The commands registered on one page's GUI root. */
export function pageCommands(
  commands: GuiState["commands"],
  root: string | null,
): GuiState["commands"] {
  const selected: GuiState["commands"] = {};
  for (const [uuid, command] of Object.entries(commands))
    if (command.container_uuid === root) selected[uuid] = command;
  return selected;
}

export function useSelectedPageGuiRoot(): string | null {
  return useViewer().useViewport(selectedPageGuiRoot);
}

/** The selected page's commands: what the palette lists and the hotkeys
 * trigger. The same object until the commands or the page change. */
export function useSelectedPageCommands(): GuiState["commands"] {
  const root = useSelectedPageGuiRoot();
  const commands = useViewer().useGui((state) => state.commands);
  return React.useMemo(() => pageCommands(commands, root), [commands, root]);
}
