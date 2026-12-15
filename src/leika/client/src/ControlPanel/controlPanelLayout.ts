// Where the control panel sits, remembered per server and workspace. Until
// the viewer moves, resizes or collapses it, it follows the theme's
// `control_layout`; after that the viewer's arrangement wins until a press
// held still on the header resets it.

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
export const FLOATING_INSET_PX = 16;
/** The margin around a docked panel's card, the panes' own gap, so its top
 * and bottom line up with theirs. The canvas's gap sets it off from them. */
export const DOCKED_INSET_PX = 8;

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
    /** Point the session at the server's workspace (null until the page or
     * the server names it) and the theme's starting placement. */
    sync(
      server: string,
      workspaceId: string | null,
      nextConfigured: ControlPlacement,
    ) {
      const configuredChanged = nextConfigured !== configured;
      configured = nextConfigured;
      // Until the workspace is named, the panel stays put and nothing is
      // saved.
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
  const session = React.use(ControlPanelContext);
  if (session === null)
    throw new Error("useControlPanel must be used within ControlPanelContext");
  return session;
}

/** The width the canvas gives up to the desktop panel docked expanded at
 * `edge`, its card and the margin outside it, else 0. */
export function useDockedWidth(
  edge: "left" | "right",
  mobile: boolean,
): number {
  return useControlPanel().store((layout) =>
    !mobile && layout.placement === edge && !layout.collapsed
      ? layout.width + DOCKED_INSET_PX
      : 0,
  );
}

/** The phone sheet's height, which folding leaves alone: the sheet slides
 * down until its header alone shows. */
export const SHEET_HEIGHT = "60vh";

/** Where the phone sheet rests, open or folded, as the transform that also
 * carries its toasts on its top edge. */
export function sheetTransform(open: boolean): string {
  return `translateY(${open ? "0px" : `calc(${SHEET_HEIGHT} - var(--leika-panel-header))`})`;
}

/** How the sheet and its toasts settle once let go: Leika's curve over an
 * edge-attached sheet's half second, and at once under reduced motion or
 * while a finger holds the sheet. */
export const SHEET_SETTLE =
  "transition-transform duration-500 ease-out motion-reduce:transition-none data-leika-sheet-held:transition-none";

/** Whether the phone sheet stands open: while it shows controls, else it is
 * folded to its header. */
export function useSheetOpen(): boolean {
  const expanded = !useControlPanel().store((layout) => layout.collapsed);
  return useSelectedPageHasGui() && expanded;
}

/** The element focused within the panel's contents as the chrome holding
 * them let go, for the next chrome to focus again. */
const heldFocus = new WeakMap<HTMLElement, HTMLElement>();

/** A ref that moves the panel's contents, `element`, into the element it is
 * set on, keeping keyboard focus where it was within them. The old chrome
 * lets go before it leaves the document, which takes focus, so focus is
 * noted then. */
export function useHoldPanelContents(element: HTMLElement) {
  return React.useCallback(
    (holder: HTMLElement | null) => {
      if (holder === null) {
        const focused = document.activeElement;
        if (focused instanceof HTMLElement && element.contains(focused))
          heldFocus.set(element, focused);
        return;
      }
      const focused = heldFocus.get(element);
      heldFocus.delete(element);
      if (element.parentNode === holder) return;
      holder.append(element);
      focused?.focus({ preventScroll: true });
    },
    [element],
  );
}
