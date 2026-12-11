import React from "react";
import { createStore, createKeyedStore } from "../store";

import {
  CommandUpdateMessage,
  GuiComponentMessage,
  GuiFormSubmitMessage,
  GuiModalMessage,
  GuiRemoveMessage,
  GuiTabMessage,
  GuiTabUpdateMessage,
  GuiUpdateMessage,
  Message,
  RegisterCommandMessage,
  RemoveCommandMessage,
  ThemeConfigurationMessage,
  isGuiComponentMessage,
} from "../WebsocketMessages";

export interface GuiState {
  theme: ThemeConfigurationMessage;
  /** Server-provided namespace for browser-owned workspace state. */
  workspaceId: string | null;
  websocketState: "connected" | "reconnecting" | "inactive";
  /** A terminal connection error, shown in place of the connection status.
   * Routine socket losses do not set one. */
  connectionError: string | null;
  /** Each nonempty container's members, page roots included. */
  guiUuidSetFromContainerUuid: {
    [containerUuid: string]: { [uuid: string]: true } | undefined;
  };
  modals: GuiModalMessage[];
  /** Each tab group's tabs, in order. */
  tabsFromGroupUuid: { [groupUuid: string]: GuiTab[] | undefined };
  guiOrderFromUuid: { [id: string]: number };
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
}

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

export function isGuiStateMessage(
  message: Message,
): message is GuiStateMessage {
  switch (message.type) {
    case "GuiModalMessage":
    case "GuiRemoveMessage":
    case "GuiUpdateMessage":
    case "GuiTabMessage":
    case "GuiTabUpdateMessage":
    case "GuiFormSubmitMessage":
    case "RegisterCommandMessage":
    case "CommandUpdateMessage":
    case "RemoveCommandMessage":
      return true;
    default:
      return isGuiComponentMessage(message);
  }
}

/** State that belongs to one connection and is cleared when it ends. The
 * workspace ID is among it so a new session cannot read or write the previous
 * workspace's layout before its own WorkspaceConfigurationMessage. */
const connectionGuiState = {
  workspaceId: null,
  guiUuidSetFromContainerUuid: {},
  modals: [],
  tabsFromGroupUuid: {},
  guiOrderFromUuid: {},
  lastFormSubmit: null,
  uploadsInProgress: {},
  commands: {},
  videoTimelines: {},
} satisfies Omit<GuiState, "theme" | "websocketState" | "connectionError">;

const cleanGuiState: GuiState = {
  // Matches the server's default, so the scheme does not change under the
  // viewer when the first theme message arrives.
  theme: {
    type: "ThemeConfigurationMessage",
    control_layout: "left",
    theme: "auto",
  },
  websocketState: "inactive",
  connectionError: null,
  ...connectionGuiState,
};

/** Apply property and value updates to a GUI component, returning the same
 * config when nothing changed so its subscribers do not re-render. */
function applyGuiConfigUpdate(
  config: GuiComponentMessage,
  updates: Record<string, unknown>,
): GuiComponentMessage {
  // `value` is the top-level field of an input; a display element such as
  // the progress bar keeps its `value` among its props.
  const { value, ...rest } = updates;
  const isInput = "value" in config;
  const propUpdates = isInput ? rest : updates;
  const props = config.props as Record<string, unknown>;
  let next = config;
  if (
    isInput &&
    "value" in updates &&
    !Object.is((config as { value?: unknown }).value, value)
  )
    next = { ...next, value } as GuiComponentMessage;
  if (
    Object.entries(propUpdates).some(
      ([key, prop]) => !Object.is(props[key], prop),
    )
  )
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
  const store = createStore<GuiState>(cleanGuiState);

  // Keyed by UUID so one component's update re-renders one component.
  const configStore = createKeyedStore<GuiComponentMessage>();
  const tabOwnerFromUuid = new Map<string, string>();

  const applyMessages = (messages: readonly GuiStateMessage[]) => {
    if (messages.length === 0) return;
    const state = store.get();
    const configUpdates: Record<string, GuiComponentMessage | undefined> = {};
    const config = (uuid: string) =>
      Object.hasOwn(configUpdates, uuid)
        ? configUpdates[uuid]
        : configStore.get(uuid);
    // Copy each record only once it changes, so a frame of value updates
    // leaves the tree, order and modal snapshots (and their selectors) alone.
    const draft: Partial<GuiState> = {};
    const edit = <K extends EditableField>(key: K): GuiState[K] =>
      (draft[key] ??= { ...state[key] }) as GuiState[K];
    const copiedContainers = new Set<string>();
    const members = (containerUuid: string) => {
      const containers = edit("guiUuidSetFromContainerUuid");
      if (!copiedContainers.has(containerUuid)) {
        containers[containerUuid] = { ...containers[containerUuid] };
        copiedContainers.add(containerUuid);
      }
      return containers[containerUuid]!;
    };
    let modals: Map<string, GuiModalMessage> | undefined;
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
        if (previous !== undefined)
          delete members(previous.container_uuid)[uuid];
        configUpdates[uuid] = undefined;
        delete edit("guiOrderFromUuid")[uuid];
        delete edit("uploadsInProgress")[uuid];
        if (previous?.type === "GuiTabGroupMessage")
          delete edit("tabsFromGroupUuid")[uuid];
      }
    };

    for (const message of messages) {
      if (isGuiComponentMessage(message)) {
        const previous = config(message.uuid);
        const next = message;
        if (previous?.container_uuid !== next.container_uuid) {
          if (previous !== undefined)
            delete members(previous.container_uuid)[next.uuid];
          members(next.container_uuid)[next.uuid] = true;
        }
        edit("guiOrderFromUuid")[next.uuid] = next.props.order;
        configUpdates[next.uuid] = ownImageBytes(next, previous);
        continue;
      }
      switch (message.type) {
        case "GuiUpdateMessage": {
          const current = config(message.uuid);
          if (current === undefined) break;
          configUpdates[message.uuid] = ownImageBytes(
            applyGuiConfigUpdate(current, message.updates),
            current,
          );
          if (typeof message.updates.order === "number")
            edit("guiOrderFromUuid")[message.uuid] = message.updates.order;
          break;
        }
        case "GuiRemoveMessage":
          // A modal closes through the same removal as any container.
          if (
            modals?.has(message.uuid) ??
            state.modals.some((modal) => modal.uuid === message.uuid)
          )
            editModals().delete(message.uuid);
          remove([...message.removed_uuids, message.uuid]);
          break;
        case "GuiTabMessage":
        case "GuiTabUpdateMessage": {
          const tab = { uuid: message.uuid, props: message.props };
          tabOwnerFromUuid.set(message.uuid, message.group_uuid);
          const tabs = edit("tabsFromGroupUuid");
          const current = tabs[message.group_uuid] ?? [];
          tabs[message.group_uuid] = current.some(
            (other) => other.uuid === message.uuid,
          )
            ? current.map((other) =>
                other.uuid === message.uuid ? tab : other,
              )
            : [...current, tab];
          break;
        }
        case "GuiModalMessage":
          editModals().set(message.uuid, message);
          break;
        case "GuiFormSubmitMessage": {
          const previous = draft.lastFormSubmit ?? state.lastFormSubmit;
          draft.lastFormSubmit = {
            uuid: message.uuid,
            count: (previous?.count ?? 0) + 1,
          };
          break;
        }
        case "RegisterCommandMessage":
          edit("commands")[message.uuid] = message;
          break;
        case "CommandUpdateMessage": {
          const command = edit("commands")[message.uuid];
          if (command === undefined) break;
          edit("commands")[message.uuid] = {
            ...command,
            props: { ...command.props, ...message.updates },
          };
          break;
        }
        case "RemoveCommandMessage":
          delete edit("commands")[message.uuid];
          break;
      }
    }

    for (const [uuid, next] of Object.entries(configUpdates)) {
      const group =
        next?.type === "GuiVideoControlsMessage" && next.props._timeline
          ? next.props.sync_group
          : undefined;
      if ((draft.videoTimelines ?? state.videoTimelines)[uuid] === group)
        continue;
      if (group === undefined) delete edit("videoTimelines")[uuid];
      else edit("videoTimelines")[uuid] = group;
    }
    for (const containerUuid of copiedContainers) {
      const containers = draft.guiUuidSetFromContainerUuid!;
      if (Object.keys(containers[containerUuid]!).length === 0)
        delete containers[containerUuid];
    }
    if (modals !== undefined)
      draft.modals = [...modals.values()].sort(
        (left, right) => left.order - right.order,
      );
    configStore.set(configUpdates);
    store.set(draft);
  };

  const actions = {
    setTheme: (theme: ThemeConfigurationMessage) => store.set({ theme }),
    /** Apply server GUI messages in order as one state transaction. */
    applyMessages,
    /** Apply a local edit, ahead of the message that reports it to Python. */
    updateGuiProps: (uuid: string, updates: Record<string, unknown>) =>
      applyMessages([{ type: "GuiUpdateMessage", uuid, updates }]),
    /** Clear the connection's GUI, keeping the theme to avoid a flash. */
    resetGui: () => {
      store.set(connectionGuiState);
      tabOwnerFromUuid.clear();
      configStore.clear();
    },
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
      store.set({
        uploadsInProgress: {
          ...uploads,
          [componentId]: {
            ...progress,
            filename: filename ?? current!.filename,
          },
        },
      });
    },
    /** Remove only the finishing transfer: a late completion from a cancelled
     * upload must not erase a newer upload on the same control. */
    clearUploadState: (componentId: string, transferUuid: string) => {
      const state = store.get();
      if (state.uploadsInProgress[componentId]?.transferUuid !== transferUuid)
        return;
      const uploadsInProgress = { ...state.uploadsInProgress };
      delete uploadsInProgress[componentId];
      store.set({ uploadsInProgress });
    },
  };

  return { store, configStore, actions };
}

type EditableField =
  | "guiUuidSetFromContainerUuid"
  | "tabsFromGroupUuid"
  | "guiOrderFromUuid"
  | "uploadsInProgress"
  | "commands"
  | "videoTimelines";

/** Own one GUI session for the lifetime of the mounted viewer. */
export function useGuiState(): GuiSession {
  return React.useState(createGuiState)[0];
}

export type GuiSession = ReturnType<typeof createGuiState>;
