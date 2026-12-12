// Where the control panel sits, remembered per server and workspace. Until
// the viewer moves, resizes or collapses it, it follows the theme's
// `control_layout`; after that the viewer's arrangement wins until a
// double-click on the header resets it.

import React from "react";

import { createStore } from "../store";
import {
  type Persisted,
  persisted,
  type PersistedStorage,
} from "../utils/persisted";
import { useViewer } from "../ViewerContext";
import type { ThemeConfigurationMessage } from "../WebsocketMessages";
import {
  CONTROL_WIDTH_PX,
  MAX_CONTROL_WIDTH_PX,
  MIN_CONTROL_WIDTH_PX,
} from "./controlWidth";
import { useSelectedPageHasGui } from "./GuiState";

export type ControlPlacement = ThemeConfigurationMessage["control_layout"];

export interface ControlPanelLayout {
  placement: ControlPlacement;
  /** A floating panel's distance from the canvas's right and top edges. */
  right: number;
  top: number;
  width: number;
  /** Shared by the desktop panel and the phone's bottom sheet. */
  collapsed: boolean;
}

/** The gap a floating panel keeps from the canvas edges it starts against. */
export const FLOATING_INSET_PX = 15;

const configuredLayout = (placement: ControlPlacement): ControlPanelLayout => ({
  placement,
  right: FLOATING_INSET_PX,
  top: FLOATING_INSET_PX,
  width: CONTROL_WIDTH_PX,
  collapsed: false,
});

/** A saved arrangement, or null for none or for anything that is not one. */
export function parseControlPanelLayout(
  stored: unknown,
): ControlPanelLayout | null {
  const { placement, right, top, collapsed } = Object(stored);
  let { width } = Object(stored);
  const valid =
    ["floating", "left", "right"].includes(placement) &&
    [right, top, width].every(Number.isFinite) &&
    typeof collapsed === "boolean";
  if (!valid) return null;
  width = Math.min(MAX_CONTROL_WIDTH_PX, Math.max(MIN_CONTROL_WIDTH_PX, width));
  return { placement, right, top, width, collapsed };
}

export function createControlPanelSession(storage?: PersistedStorage | null) {
  const store = createStore(configuredLayout("left"));
  /** The workspace's saved arrangement, while the server has named one. */
  let saved: Persisted<ControlPanelLayout | null> | null = null;
  let savedKey: string | null = null;
  let configured: ControlPlacement = "left";
  let arranged = false;

  return {
    store,
    /** Point the session at the server's workspace (null until the server
     * names it) and the theme's starting placement. */
    sync(
      server: string,
      workspaceId: string | null,
      nextConfigured: ControlPlacement,
    ) {
      const configuredChanged = nextConfigured !== configured;
      configured = nextConfigured;
      // A reconnect clears the workspace until the server names it again;
      // meanwhile the panel stays put and nothing is saved.
      const key =
        workspaceId === null
          ? null
          : `leika.control-panel:${server}:${workspaceId}`;
      if (key !== null && key !== savedKey) {
        saved = persisted(key, parseControlPanelLayout, storage);
        arranged = saved.get() !== null;
        store.set(saved.get() ?? configuredLayout(configured));
      } else if (configuredChanged && !arranged) {
        store.set(configuredLayout(configured));
      }
      savedKey = key;
      if (key === null) saved = null;
    },
    /** Show a change without remembering it, mid-gesture. */
    preview: (change: Partial<ControlPanelLayout>) => store.set(change),
    /** Apply a change and remember the arrangement for this workspace. */
    save(change: Partial<ControlPanelLayout> = {}) {
      store.set(change);
      arranged = true;
      saved?.set(store.get());
    },
    /** Forget the arrangement and follow the theme again. */
    reset() {
      arranged = false;
      store.set(configuredLayout(configured));
      saved?.set(null);
    },
  };
}

export type ControlPanelSession = ReturnType<typeof createControlPanelSession>;

export const ControlPanelContext =
  React.createContext<ControlPanelSession | null>(null);

/** The viewer's control-panel session, for the app root to provide. */
export function useControlPanelSession(): ControlPanelSession {
  const viewer = useViewer();
  const workspaceId = viewer.useGui((state) => state.workspaceId);
  const configured = viewer.useGui((state) => state.theme.control_layout);
  const [session] = React.useState(() => createControlPanelSession());
  React.useLayoutEffect(
    () => session.sync(viewer.server, workspaceId, configured),
    [session, viewer.server, workspaceId, configured],
  );
  return session;
}

export function useControlPanel(): ControlPanelSession {
  const session = React.useContext(ControlPanelContext);
  if (session === null)
    throw new Error("useControlPanel must be used within ControlPanelContext");
  return session;
}

/** The width the canvas gives up to the desktop panel docked expanded at
 * `edge`, else 0. */
export function useDockedWidth(
  edge: "left" | "right",
  mobile: boolean,
): number {
  return useControlPanel().store((layout) =>
    !mobile && layout.placement === edge && !layout.collapsed
      ? layout.width
      : 0,
  );
}

/** The phone sheet's height: 60% of the window while it shows controls,
 * else its header alone. */
export function useSheetHeight(): string {
  const expanded = !useControlPanel().store((layout) => layout.collapsed);
  const hasGui = useSelectedPageHasGui();
  return expanded && hasGui ? "60vh" : "var(--leika-panel-header)";
}
