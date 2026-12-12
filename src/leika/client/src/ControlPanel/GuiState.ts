import React from "react";

import { createKeyedStore, createStore } from "../store";
import { shallowArrayEqual } from "../utils/shallowArrayEqual";
import { useViewer } from "../ViewerContext";
import type { ViewportState } from "../viewport/ViewportState";
import {
  type CommandUpdateMessage,
  type GuiComponentMessage,
  type GuiFormSubmitMessage,
  type GuiModalMessage,
  type GuiRemoveMessage,
  type GuiTabMessage,
  type GuiTabUpdateMessage,
  type GuiUpdateMessage,
  isGuiComponentMessage,
  type Message,
  type RegisterCommandMessage,
  type RemoveCommandMessage,
  type ThemeConfigurationMessage,
} from "../WebsocketMessages";

export interface GuiState {
  theme: ThemeConfigurationMessage;
  /** Server-provided namespace for browser-owned workspace state, kept
   * through a reconnect until the new connection names its own. */
  workspaceId: string | null;
  websocketState: "connected" | "reconnecting" | "inactive";
  /** A terminal connection error, which the connection popout shows.
   * Routine socket losses do not set one. */
  connectionError: string | null;
  /** Each nonempty container's children in display order, page roots
   * included. A list keeps its identity until its order changes. */
  childrenFromContainerUuid: { [containerUuid: string]: string[] | undefined };
  /** Open modals in order, and those closing until their exit ends. */
  modals: GuiModal[];
  /** Each tab group's tabs, in order. */
  tabsFromGroupUuid: { [groupUuid: string]: GuiTab[] | undefined };
  /** The latest form submit, as its form's UUID and a rising count. A form's
   * popout closes when the count changes. */
  lastFormSubmit: { uuid: string; count: number } | null;
  uploadsInProgress: {
    [uuid: string]: {
      transferUuid: string;
      uploadedBytes: number;
      totalBytes: number;
      filename: string;
    };
  };
  /** Registered command palette actions of every page, keyed by UUID. */
  commands: { [uuid: string]: RegisterCommandMessage };
  /** Video controls whose timeline Python asked for: UUID to sync group. */
  videoTimelines: { [uuid: string]: string };
  /** Whether the connection's GUI has all arrived, which it has once its
   * first page is ready. While "streaming", a page may have controls still
   * to come. While "retained", a reconnect keeps the previous connection's
   * GUI on screen, inert, and holds the new one's until it has all arrived,
   * so it replaces the old one at once. */
  replay: "streaming" | "retained" | "complete";
}

/** A modal, `closing` once Python has removed it or the viewer has dismissed
 * it: it keeps its controls through its exit, and goes by `dropModal`. A
 * replay of a dismissed modal Python still has open shows it open again. */
export type GuiModal = GuiModalMessage & { closing?: boolean };

/** One tab of a tab group: the container it shows, and its label and icon. */
export type GuiTab = Pick<GuiTabMessage, "uuid" | "props">;

/** Server messages that change the GUI tree, modals or commands. */
export type GuiStateMessage =
  | GuiComponentMessage
  | GuiModalMessage
  | GuiRemoveMessage
  | GuiUpdateMessage
  | GuiTabMessage
  | GuiTabUpdateMessage
  | GuiFormSubmitMessage
  | RegisterCommandMessage
  | CommandUpdateMessage
  | RemoveCommandMessage;

const GUI_STATE_TYPES = new Set<string>([
  "GuiModalMessage",
  "GuiRemoveMessage",
  "GuiUpdateMessage",
  "GuiTabMessage",
  "GuiTabUpdateMessage",
  "GuiFormSubmitMessage",
  "RegisterCommandMessage",
  "CommandUpdateMessage",
  "RemoveCommandMessage",
]);

export const isGuiStateMessage = (
  message: Message,
): message is GuiStateMessage =>
  GUI_STATE_TYPES.has(message.type) || isGuiComponentMessage(message);

/** State that belongs to one connection and is cleared when it is replaced. */
const connectionGuiState = {
  childrenFromContainerUuid: {},
  modals: [],
  tabsFromGroupUuid: {},
  lastFormSubmit: null,
  uploadsInProgress: {},
  commands: {},
  videoTimelines: {},
  replay: "streaming",
} satisfies Omit<
  GuiState,
  "theme" | "workspaceId" | "websocketState" | "connectionError"
>;

type EditableField =
  | "childrenFromContainerUuid"
  | "tabsFromGroupUuid"
  | "uploadsInProgress"
  | "commands"
  | "videoTimelines";

/** Apply property and value updates to a GUI component, returning the same
 * config when nothing changed so its subscribers do not re-render. An input's
 * `value` is top-level; a display element such as the progress bar keeps its
 * `value` among its props. */
function applyGuiConfigUpdate(
  config: GuiComponentMessage,
  updates: Record<string, unknown>,
): GuiComponentMessage {
  const { value, ...rest } = updates;
  const isInput = "value" in config;
  const propUpdates = isInput ? rest : updates;
  const props = config.props as Record<string, unknown>;
  let next = config;
  if (isInput && "value" in updates && !Object.is(config.value, value))
    next = { ...next, value } as GuiComponentMessage;
  if (Object.entries(propUpdates).some(([key, v]) => !Object.is(props[key], v)))
    next = {
      ...next,
      props: { ...props, ...propUpdates },
    } as GuiComponentMessage;
  return next;
}

/** Image bytes arrive as views into their whole websocket frame; a retained
 * control keeps only its own bytes. Unchanged bytes keep their identity so the
 * image is not decoded again. */
function ownImageBytes(
  config: GuiComponentMessage,
  previous: GuiComponentMessage | undefined,
): GuiComponentMessage {
  if (
    config.type !== "GuiImageMessage" ||
    (previous?.type === "GuiImageMessage" &&
      config.props._data === previous.props._data)
  )
    return config;
  return {
    ...config,
    props: { ...config.props, _data: config.props._data.slice() },
  };
}

/** Create an independent GUI session without mounting a React component. */
export function createGuiState() {
  const store = createStore<GuiState>({
    // The server's default, so the scheme does not change under the viewer
    // when the first theme message arrives.
    theme: {
      type: "ThemeConfigurationMessage",
      control_layout: "left",
      theme: null,
    },
    // The client connects as it starts, so the mark turns from its first
    // frame rather than starting gray.
    websocketState: "reconnecting",
    connectionError: null,
    workspaceId: null,
    ...connectionGuiState,
  });
  // Keyed by UUID so one component's update re-renders one component.
  const configStore = createKeyedStore<GuiComponentMessage>();
  const tabOwnerFromUuid = new Map<string, string>();
  // Membership in insertion order, which breaks ties between equal orders.
  const membersFromContainerUuid = new Map<string, Set<string>>();
  // Each closing modal's removal, applied once its exit ends.
  const modalRemovals = new Map<string, GuiRemoveMessage>();
  // The viewer's latest edit of each control that Python has yet to answer.
  const unansweredEdits = new Map<string, number>();

  const apply = (messages: readonly GuiStateMessage[]) => {
    if (messages.length === 0) return;
    const state = store.get();
    // A Map, so any UUID is a key, even `__proto__`.
    const configUpdates = new Map<string, GuiComponentMessage | undefined>();
    const config = (uuid: string) =>
      configUpdates.has(uuid) ? configUpdates.get(uuid) : configStore.get(uuid);
    // Copy each record only once it changes, so a frame of value updates
    // leaves the tree and modal snapshots (and their selectors) alone.
    const draft: Partial<GuiState> = {};
    const edit = <K extends EditableField>(key: K): GuiState[K] =>
      (draft[key] ??= { ...state[key] }) as GuiState[K];
    const reordered = new Set<string>();
    const move = (uuid: string, from?: string, to?: string) => {
      if (from !== undefined) membersFromContainerUuid.get(from)?.delete(uuid);
      if (to !== undefined) {
        const members = membersFromContainerUuid.get(to) ?? new Set();
        membersFromContainerUuid.set(to, members.add(uuid));
      }
      for (const container of [from, to])
        if (container !== undefined) reordered.add(container);
    };
    let modals: Map<string, GuiModal> | undefined;
    const editModals = () =>
      (modals ??= new Map(state.modals.map((modal) => [modal.uuid, modal])));

    // Python lists every removed descendant, tabs included, so removal needs
    // no local walk.
    const remove = (uuids: readonly string[]) => {
      for (const uuid of uuids) {
        const groupUuid = tabOwnerFromUuid.get(uuid);
        if (groupUuid !== undefined) {
          tabOwnerFromUuid.delete(uuid);
          const tabs = edit("tabsFromGroupUuid");
          // Absent when the group was removed first, in the same removal.
          tabs[groupUuid] &&= tabs[groupUuid].filter(
            (tab) => tab.uuid !== uuid,
          );
          continue;
        }
        const previous = config(uuid);
        move(uuid, previous?.container_uuid);
        configUpdates.set(uuid, undefined);
        unansweredEdits.delete(uuid);
        delete edit("uploadsInProgress")[uuid];
        if (previous?.type === "GuiTabGroupMessage")
          delete edit("tabsFromGroupUuid")[uuid];
      }
    };

    for (const message of messages) {
      if (isGuiComponentMessage(message)) {
        const previous = config(message.uuid);
        if (previous?.container_uuid !== message.container_uuid)
          move(message.uuid, previous?.container_uuid, message.container_uuid);
        else if (previous.props.order !== message.props.order)
          reordered.add(message.container_uuid);
        configUpdates.set(message.uuid, ownImageBytes(message, previous));
        continue;
      }
      switch (message.type) {
        case "GuiUpdateMessage": {
          const current = config(message.uuid);
          if (current === undefined) break;
          // The viewer's own edit, named by `_edit`, shows at once. Python's
          // values for that control then wait until an update lists the edit
          // in `_edits`, answering it with the value Python keeps.
          const { _edit, _edits, ...updates } = message.updates;
          const unanswered = unansweredEdits.get(message.uuid);
          if (_edit !== undefined)
            unansweredEdits.set(message.uuid, _edit as number);
          else if (unanswered !== undefined) {
            if ((_edits as number[] | undefined)?.includes(unanswered))
              unansweredEdits.delete(message.uuid);
            else delete updates.value;
          }
          configUpdates.set(
            message.uuid,
            ownImageBytes(applyGuiConfigUpdate(current, updates), current),
          );
          if ("order" in updates) reordered.add(current.container_uuid);
          break;
        }
        case "GuiRemoveMessage": {
          const modal = modals
            ? modals.get(message.uuid)
            : state.modals.find(({ uuid }) => uuid === message.uuid);
          if (modal === undefined)
            remove([...message.removed_uuids, message.uuid]);
          else {
            editModals().set(message.uuid, { ...modal, closing: true });
            modalRemovals.set(message.uuid, message);
          }
          break;
        }
        case "GuiTabMessage":
        case "GuiTabUpdateMessage": {
          const tab = { uuid: message.uuid, props: message.props };
          tabOwnerFromUuid.set(message.uuid, message.group_uuid);
          const tabs = edit("tabsFromGroupUuid");
          const current = tabs[message.group_uuid] ?? [];
          tabs[message.group_uuid] = current.some(
            ({ uuid }) => uuid === tab.uuid,
          )
            ? current.map((other) => (other.uuid === tab.uuid ? tab : other))
            : [...current, tab];
          break;
        }
        case "GuiModalMessage":
          editModals().set(message.uuid, message);
          break;
        case "GuiFormSubmitMessage": {
          const previous = draft.lastFormSubmit ?? state.lastFormSubmit;
          const count = (previous?.count ?? 0) + 1;
          draft.lastFormSubmit = { uuid: message.uuid, count };
          break;
        }
        case "RegisterCommandMessage":
          edit("commands")[message.uuid] = message;
          break;
        case "CommandUpdateMessage": {
          const command = (draft.commands ?? state.commands)[message.uuid];
          if (command === undefined) break;
          const props = { ...command.props, ...message.updates };
          edit("commands")[message.uuid] = { ...command, props };
          break;
        }
        case "RemoveCommandMessage":
          delete edit("commands")[message.uuid];
          break;
      }
    }

    for (const [uuid, next] of configUpdates) {
      const group =
        next?.type === "GuiVideoControlsMessage" && next.props._timeline
          ? next.props.sync_group
          : undefined;
      if ((draft.videoTimelines ?? state.videoTimelines)[uuid] === group)
        continue;
      if (group === undefined) delete edit("videoTimelines")[uuid];
      else edit("videoTimelines")[uuid] = group;
    }
    const order = (uuid: string) => config(uuid)!.props.order;
    for (const containerUuid of reordered) {
      const members = membersFromContainerUuid.get(containerUuid);
      // A stable sort keeps insertion order between equal orders.
      const children = [...(members ?? [])].sort((a, b) => order(a) - order(b));
      const previous = state.childrenFromContainerUuid[containerUuid];
      if (children.length === 0) {
        membersFromContainerUuid.delete(containerUuid);
        if (previous !== undefined)
          delete edit("childrenFromContainerUuid")[containerUuid];
      } else if (!shallowArrayEqual(previous, children))
        edit("childrenFromContainerUuid")[containerUuid] = children;
    }
    if (modals !== undefined)
      draft.modals = [...modals.values()].sort((a, b) => a.order - b.order);
    configStore.set(configUpdates);
    store.set(draft);
  };

  /** The new connection's messages, while the previous one's GUI shows. */
  let held: GuiStateMessage[] = [];
  const reset = () => {
    held = [];
    store.set(connectionGuiState);
    tabOwnerFromUuid.clear();
    membersFromContainerUuid.clear();
    modalRemovals.clear();
    unansweredEdits.clear();
    configStore.clear();
  };
  /** Show the new connection's GUI in place of a retained one. */
  const release = () => {
    if (store.get().replay !== "retained") return;
    const messages = held;
    reset();
    apply(messages);
  };

  const actions = {
    setTheme: (theme: ThemeConfigurationMessage) => store.set({ theme }),
    /** Apply server GUI messages in order as one state transaction, or hold
     * them while a retained GUI shows. */
    applyMessages: (messages: readonly GuiStateMessage[]) => {
      if (store.get().replay === "retained") held.push(...messages);
      else apply(messages);
    },
    /** Close a modal the viewer dismissed. */
    dismissModal: (uuid: string) => {
      const { modals } = store.get();
      store.set({
        modals: modals.map((modal) =>
          modal.uuid === uuid ? { ...modal, closing: true } : modal,
        ),
      });
    },
    /** Remove a closing modal once its exit has ended; one a replay showed
     * again meanwhile stays. One Python closed takes its controls with it; a
     * dismissed one's go when Python's removal arrives. */
    dropModal: (uuid: string) => {
      const { modals } = store.get();
      if (!modals.some((modal) => modal.uuid === uuid && modal.closing)) return;
      store.set({ modals: modals.filter((modal) => modal.uuid !== uuid) });
      const removal = modalRemovals.get(uuid);
      modalRemovals.delete(uuid);
      if (removal !== undefined) apply([removal]);
    },
    /** Show the viewer's edit of a control's value at once, and return the
     * update that reports it to Python, named so Python's answer can be told
     * apart from its other values for that control. */
    edit: (uuid: string, value: unknown): GuiUpdateMessage => {
      const _edit = Math.floor(Math.random() * Number.MAX_SAFE_INTEGER);
      const message: GuiUpdateMessage = {
        type: "GuiUpdateMessage",
        uuid,
        updates: { value, _edit },
      };
      apply([message]);
      return message;
    },
    /** Keep the GUI on screen for the next connection's to replace. One still
     * streaming is cleared instead, as the next connection streams it whole. */
    retain: () => {
      if (store.get().replay === "streaming") reset();
      else {
        held = [];
        store.set({ replay: "retained" });
      }
    },
    /** Show the new connection's GUI now, though it may still be arriving. */
    release,
    /** Record that the connection's GUI has all arrived, showing it in place
     * of a retained one. */
    completeReplay: () => {
      release();
      store.set({ replay: "complete" });
    },
    /** Clear the connection's GUI, keeping the theme to avoid a flash. */
    resetGui: reset,
    /** Record upload progress. A filename starts a new upload, superseding
     * the control's previous one; progress from a superseded transfer is
     * dropped. */
    updateUploadState: ({
      componentId,
      filename,
      ...progress
    }: {
      componentId: string;
      transferUuid: string;
      uploadedBytes: number;
      totalBytes: number;
      filename?: string;
    }) => {
      const uploads = store.get().uploadsInProgress;
      const current = uploads[componentId];
      if (
        filename === undefined &&
        current?.transferUuid !== progress.transferUuid
      )
        return;
      const upload = { ...progress, filename: filename ?? current!.filename };
      store.set({ uploadsInProgress: { ...uploads, [componentId]: upload } });
    },
    /** Remove only the finishing transfer: a late completion from a cancelled
     * upload must not erase a newer upload on the same control. */
    clearUploadState: (componentId: string, transferUuid: string) => {
      const { [componentId]: upload, ...rest } = store.get().uploadsInProgress;
      if (upload?.transferUuid === transferUuid)
        store.set({ uploadsInProgress: rest });
    },
  };

  return { store, configStore, actions };
}

export type GuiSession = ReturnType<typeof createGuiState>;

/** The generated-GUI container that holds a page's top-level controls, and
 * that its commands name. Python derives the same ID from the page's ID. */
export const pageGuiRoot = (pageId: string) => `page:${pageId}`;

/** The selected page's GUI root, or null until the catalog has chosen one. */
export const selectedPageGuiRoot = ({
  activePageId,
}: Pick<ViewportState, "activePageId">) =>
  activePageId === null ? null : pageGuiRoot(activePageId);

/** Whether the selected page has controls, taken to while they may still be
 * on their way: without them, either chrome of the control panel is its
 * header alone. */
export function useSelectedPageHasGui(): boolean {
  const viewer = useViewer();
  const root = viewer.useViewport(selectedPageGuiRoot);
  return viewer.useGui(
    (state) =>
      state.replay === "streaming" ||
      (root !== null && state.childrenFromContainerUuid[root] !== undefined),
  );
}

/** The commands registered on one page's GUI root. */
export function pageCommands(
  commands: GuiState["commands"],
  root: string | null,
): GuiState["commands"] {
  return Object.fromEntries(
    Object.entries(commands).filter(([, c]) => c.container_uuid === root),
  );
}

/** The selected page's commands: what the palette lists and the hotkeys
 * trigger. The same object until the commands or the page change. */
export function useSelectedPageCommands(): GuiState["commands"] {
  const viewer = useViewer();
  const root = viewer.useViewport(selectedPageGuiRoot);
  const commands = viewer.useGui((state) => state.commands);
  return React.useMemo(() => pageCommands(commands, root), [commands, root]);
}
