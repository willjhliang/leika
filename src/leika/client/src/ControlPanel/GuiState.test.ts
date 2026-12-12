import { describe, expect, it } from "vitest";

import type {
  GuiCheckboxMessage,
  GuiFolderMessage,
  GuiImageMessage,
  GuiProgressBarMessage,
  GuiTabMessage,
  RegisterCommandMessage,
} from "../WebsocketMessages";
import {
  createGuiState,
  type GuiStateMessage,
  pageCommands,
  pageGuiRoot,
  selectedPageGuiRoot,
} from "./GuiState";

const ROOT = pageGuiRoot("default");

const folder = (uuid: string, container = ROOT, order = 0) =>
  ({
    type: "GuiFolderMessage",
    uuid,
    container_uuid: container,
    props: {
      order,
      label: uuid,
      visible: true,
      expand_by_default: false,
      popup: false,
    },
  }) satisfies GuiFolderMessage;

const tab = (uuid: string, group: string, label = uuid) =>
  ({
    type: "GuiTabMessage",
    uuid,
    group_uuid: group,
    props: { label, _icon_html: null },
  }) satisfies GuiTabMessage;

const command = (uuid: string, container = ROOT) =>
  ({
    type: "RegisterCommandMessage",
    uuid,
    container_uuid: container,
    props: {
      label: uuid,
      description: null,
      hotkey: null,
      modifier: null,
      _icon_html: null,
      disabled: false,
    },
  }) satisfies RegisterCommandMessage;

const removal = (uuid: string, removed: string[] = []) =>
  ({ type: "GuiRemoveMessage", uuid, removed_uuids: removed }) as const;

const reorder = (uuid: string, order: number) =>
  ({ type: "GuiUpdateMessage", uuid, updates: { order } }) as const;

function session(...messages: GuiStateMessage[]) {
  const gui = createGuiState();
  gui.actions.applyMessages(messages);
  const children = (container = ROOT) =>
    gui.store.get().childrenFromContainerUuid[container];
  const tabs = (group: string) =>
    gui.store.get().tabsFromGroupUuid[group]?.map(({ props }) => props.label);
  return { ...gui, children, tabs };
}

describe("createGuiState", () => {
  it("keeps modals in protocol order and replaces a redeclared modal", () => {
    const modal = (uuid: string, order: number, title = uuid) =>
      ({ type: "GuiModalMessage", uuid, order, title }) as const;
    const gui = session(modal("c", 20), modal("a", 5), modal("b", 10));
    gui.actions.applyMessages([modal("c", 1, "Replacement")]);
    const { modals } = gui.store.get();
    expect(modals.map(({ uuid }) => uuid)).toEqual(["c", "a", "b"]);
    expect(modals[0].title).toBe("Replacement");
  });

  it("orders each container's children, ties in arrival order", () => {
    const gui = session(
      folder("late", ROOT, 2),
      folder("tied-1", ROOT, 1),
      folder("tied-2", ROOT, 1),
      folder("__proto__", "panel", 1),
      folder("constructor", "panel", 0),
    );
    expect(gui.children()).toEqual(["tied-1", "tied-2", "late"]);
    expect(gui.children("panel")).toEqual(["constructor", "__proto__"]);

    gui.actions.applyMessages([reorder("late", 0)]);
    expect(gui.children()).toEqual(["late", "tied-1", "tied-2"]);
  });

  it("keeps each child list until its own order changes", () => {
    const gui = session(
      folder("a", ROOT, 1),
      folder("b", ROOT, 2),
      folder("other", "panel"),
    );
    const before = gui.store.get().childrenFromContainerUuid;
    // A server may renumber ranks without moving any controls.
    gui.actions.applyMessages([reorder("a", 3), reorder("b", 4)]);
    gui.actions.applyMessages([folder("added", "panel", 1)]);
    const after = gui.store.get().childrenFromContainerUuid;
    expect(after[ROOT]).toBe(before[ROOT]);
    expect(after.panel).not.toBe(before.panel);
    expect(after.panel).toEqual(["other", "added"]);
  });

  it("moves a redeclared component out of its previous container", () => {
    const gui = session(folder("left"), folder("right", ROOT, 1));
    gui.actions.applyMessages([folder("shared", "left")]);
    gui.actions.applyMessages([folder("shared", "right", 2)]);
    expect(gui.children("left")).toBeUndefined();
    expect(gui.children("right")).toEqual(["shared"]);
    expect(gui.configStore.get("shared")?.container_uuid).toBe("right");
  });

  it("applies a create followed by updates in one frame", () => {
    const gui = session(
      folder("first", ROOT, 1),
      folder("folder"),
      { type: "GuiUpdateMessage", uuid: "folder", updates: { label: "A" } },
      reorder("folder", 7),
    );
    expect(gui.configStore.get("folder")?.props).toMatchObject({
      label: "A",
      order: 7,
    });
    expect(gui.children()).toEqual(["first", "folder"]);
  });

  it("leaves snapshots alone for property updates that change nothing else", () => {
    const gui = session(folder("folder"));
    const before = gui.store.get();
    gui.actions.updateGuiProps("folder", { label: "renamed" });
    const renamed = gui.configStore.get("folder");
    expect(renamed?.props).toMatchObject({ label: "renamed" });
    expect(gui.store.get()).toBe(before);
    gui.actions.updateGuiProps("folder", { label: "renamed" });
    expect(gui.configStore.get("folder")).toBe(renamed);
  });

  it("clears the connection's GUI on reset, keeping its workspace until another is named", () => {
    const gui = session(folder("folder"));
    gui.store.set({ workspaceId: "workspace", replay: "complete" });
    gui.actions.resetGui();
    expect(gui.store.get()).toMatchObject({
      workspaceId: "workspace",
      replay: "streaming",
    });
    expect(gui.children()).toBeUndefined();
    expect(gui.configStore.get("folder")).toBeUndefined();
    // Membership starts over: a recreated control is the only child.
    gui.actions.applyMessages([folder("again")]);
    expect(gui.children()).toEqual(["again"]);
  });

  it("keeps a retained GUI until the next connection's has all arrived, then shows that at once", () => {
    const gui = session(folder("kept"), folder("removed"));
    gui.actions.completeReplay();
    gui.actions.retain();
    // A connection that drops before its replay completes leaves nothing.
    gui.actions.applyMessages([folder("stale")]);
    gui.actions.retain();
    gui.actions.applyMessages([folder("kept"), folder("added")]);
    expect(gui.store.get().replay).toBe("retained");
    expect(gui.children()).toEqual(["kept", "removed"]);
    gui.actions.completeReplay();
    expect(gui.store.get().replay).toBe("complete");
    expect(gui.children()).toEqual(["kept", "added"]);
    expect(gui.configStore.get("removed")).toBeUndefined();
  });

  it("shows another connection's GUI as it arrives once released", () => {
    const gui = session(folder("old"));
    gui.actions.completeReplay();
    gui.actions.retain();
    gui.actions.applyMessages([folder("new")]);
    gui.actions.release();
    expect(gui.store.get().replay).toBe("streaming");
    expect(gui.children()).toEqual(["new"]);
    gui.actions.applyMessages([folder("next")]);
    expect(gui.children()).toEqual(["new", "next"]);
  });

  it("clears a GUI still streaming rather than retaining part of it", () => {
    const gui = session(folder("partial"));
    gui.actions.retain();
    expect(gui.store.get().replay).toBe("streaming");
    expect(gui.children()).toBeUndefined();
  });

  it("treats removal of an unknown component as idempotent", () => {
    const gui = session(removal("missing"));
    expect(gui.store.get().childrenFromContainerUuid).toEqual({});
  });

  it("purges the descendants the server lists in one subtree removal", () => {
    const gui = session(
      folder("folder"),
      {
        type: "GuiTabGroupMessage",
        uuid: "tabs",
        container_uuid: "folder",
        props: { order: 0, visible: true },
      },
      tab("tab", "tabs"),
      folder("nested", "tab"),
      folder("leaf", "nested"),
    );
    gui.actions.updateUploadState({
      componentId: "leaf",
      transferUuid: "transfer",
      uploadedBytes: 0,
      totalBytes: 1,
      filename: "leaf.bin",
    });
    gui.actions.applyMessages([
      removal("folder", ["tabs", "tab", "nested", "leaf"]),
    ]);
    for (const uuid of ["folder", "tabs", "nested", "leaf"])
      expect(gui.configStore.get(uuid)).toBeUndefined();
    expect(gui.store.get()).toMatchObject({
      childrenFromContainerUuid: {},
      uploadsInProgress: {},
      tabsFromGroupUuid: {},
    });
  });

  it("keeps a closing modal's subtree until the modal drops", () => {
    const modal = {
      type: "GuiModalMessage",
      uuid: "modal",
      order: 0,
      title: "",
    };
    const gui = session(
      modal as GuiStateMessage,
      folder("folder", "modal"),
      folder("leaf", "folder"),
    );
    gui.actions.applyMessages([removal("modal", ["folder", "leaf"])]);
    expect(gui.store.get().modals).toEqual([{ ...modal, closing: true }]);
    expect(gui.children("folder")).toEqual(["leaf"]);
    gui.actions.dropModal("modal");
    expect(gui.store.get().modals).toEqual([]);
    expect(gui.configStore.get("leaf")).toBeUndefined();
    expect(gui.store.get().childrenFromContainerUuid).toEqual({});
  });

  it("drops a dismissed modal, and its subtree on Python's removal", () => {
    const gui = session(
      { type: "GuiModalMessage", uuid: "modal", order: 0, title: "" },
      folder("folder", "modal"),
    );
    gui.actions.dropModal("modal");
    expect(gui.store.get().modals).toEqual([]);
    expect(gui.children("modal")).toEqual(["folder"]);
    gui.actions.applyMessages([removal("modal", ["folder"])]);
    expect(gui.store.get().modals).toEqual([]);
    expect(gui.configStore.get("folder")).toBeUndefined();
    expect(gui.store.get().childrenFromContainerUuid).toEqual({});
  });

  it("derives tab descriptors from the flat tab lifecycle", () => {
    const group = {
      type: "GuiTabGroupMessage",
      uuid: "group",
      container_uuid: ROOT,
      props: { order: 0, visible: true },
    } as const;
    const gui = session(
      group,
      tab("first", "group", "First"),
      tab("second", "group", "Second"),
      folder("child", "second"),
      { ...tab("first", "group", "Renamed"), type: "GuiTabUpdateMessage" },
    );
    expect(gui.tabs("group")).toEqual(["Renamed", "Second"]);
    // A redeclared group keeps the tabs, which have their own lifecycle.
    gui.actions.applyMessages([group]);
    expect(gui.tabs("group")).toEqual(["Renamed", "Second"]);
    expect(gui.children("second")).toEqual(["child"]);

    gui.actions.applyMessages([removal("second", ["child"])]);
    expect(gui.tabs("group")).toEqual(["Renamed"]);
    expect(gui.children("second")).toBeUndefined();
  });

  it("registers, updates and removes commands", () => {
    const gui = session(command("save"), {
      type: "CommandUpdateMessage",
      uuid: "save",
      updates: { label: "Save all" },
    });
    expect(gui.store.get().commands.save.props.label).toBe("Save all");
    gui.actions.applyMessages([{ type: "RemoveCommandMessage", uuid: "save" }]);
    expect(gui.store.get().commands).toEqual({});
  });

  it("counts form submits so a form's popout can close on each", () => {
    const submit = { type: "GuiFormSubmitMessage", uuid: "form" } as const;
    const gui = session(submit, submit);
    expect(gui.store.get().lastFormSubmit).toEqual({ uuid: "form", count: 2 });
  });

  it("detaches retained image bytes from a much larger websocket frame", () => {
    const oneByte = new Uint8Array(new ArrayBuffer(1 << 20), 512, 1);
    const gui = session({
      type: "GuiImageMessage",
      uuid: "image",
      container_uuid: ROOT,
      props: {
        order: 0,
        label: null,
        _data: oneByte as Uint8Array<ArrayBuffer>,
        _format: "png",
        _width: 1,
        _height: 1,
        visible: true,
      },
    });
    const bytes = () =>
      (gui.configStore.get("image") as GuiImageMessage).props._data;
    const retained = bytes();
    expect(retained).not.toBe(oneByte);
    expect(retained.buffer.byteLength).toBe(1);

    gui.actions.updateGuiProps("image", { label: "renamed", visible: false });
    expect(bytes()).toBe(retained);

    oneByte[0] = 99;
    gui.actions.updateGuiProps("image", { _data: oneByte });
    expect(bytes()).not.toBe(oneByte);
    expect(bytes().buffer.byteLength).toBe(1);
    expect(bytes()[0]).toBe(99);
  });

  it("keeps upload progress scoped to the transfer that owns the control", () => {
    const gui = createGuiState();
    const upload = () => gui.store.get().uploadsInProgress.upload;
    const update = (transferUuid: string, bytes: number, filename?: string) =>
      gui.actions.updateUploadState({
        componentId: "upload",
        transferUuid,
        uploadedBytes: bytes,
        totalBytes: 20,
        filename,
      });
    update("old", 0, "old.bin");
    update("old", 5);
    expect(upload()).toMatchObject({ transferUuid: "old", uploadedBytes: 5 });

    // A new selection supersedes the active display immediately, and late
    // work from the old transfer can neither overwrite nor clear it.
    update("new", 0, "new.bin");
    update("old", 10);
    gui.actions.clearUploadState("upload", "old");
    expect(upload()).toEqual({
      transferUuid: "new",
      uploadedBytes: 0,
      totalBytes: 20,
      filename: "new.bin",
    });

    gui.actions.clearUploadState("upload", "new");
    // An ACK by itself cannot recreate state after completion or reset.
    update("new", 20);
    expect(upload()).toBeUndefined();
  });

  it("keeps an input's value top-level and a display element's in its props", () => {
    const gui = session(
      {
        type: "GuiProgressBarMessage",
        uuid: "progress",
        container_uuid: ROOT,
        props: { order: 1, value: 10, animated: false, visible: true },
      },
      {
        type: "GuiCheckboxMessage",
        uuid: "checkbox",
        value: false,
        container_uuid: ROOT,
        props: {
          order: 2,
          label: "Check",
          hint: null,
          visible: true,
          disabled: false,
        },
      },
    );
    gui.actions.updateGuiProps("progress", { value: 40 });
    gui.actions.updateGuiProps("checkbox", { value: true });
    const progress = gui.configStore.get("progress") as GuiProgressBarMessage;
    expect(progress.props.value).toBe(40);
    expect("value" in progress).toBe(false);
    const checkbox = gui.configStore.get("checkbox") as GuiCheckboxMessage;
    expect(checkbox.value).toBe(true);
    expect("value" in checkbox.props).toBe(false);
  });
});

describe("page GUI roots", () => {
  it("selects the active page's root, and none before a page is chosen", () => {
    expect(selectedPageGuiRoot({ activePageId: null })).toBeNull();
    expect(selectedPageGuiRoot({ activePageId: "analysis" })).toBe(
      pageGuiRoot("analysis"),
    );
    // Distinct pages, even ones whose IDs look alike, never share a root.
    expect(pageGuiRoot("default")).not.toBe(pageGuiRoot("Default"));
  });

  it("keeps each page's top-level controls and commands under its own root", () => {
    const analysis = pageGuiRoot("analysis");
    const gui = session(folder("main"), folder("side", analysis));
    expect(gui.children()).toEqual(["main"]);
    expect(gui.children(analysis)).toEqual(["side"]);
    // A page without controls has no children, like an empty GUI.
    expect(gui.children(pageGuiRoot("empty"))).toBeUndefined();
    gui.actions.applyMessages([removal("side")]);
    expect(gui.children(analysis)).toBeUndefined();

    const commands = {
      save: command("save"),
      rerun: command("rerun", analysis),
    };
    const listed = (root: string | null) =>
      Object.keys(pageCommands(commands, root));
    expect(listed(ROOT)).toEqual(["save"]);
    expect(listed(analysis)).toEqual(["rerun"]);
    expect(listed(pageGuiRoot("empty"))).toEqual([]);
    expect(listed(null)).toEqual([]);
  });
});
