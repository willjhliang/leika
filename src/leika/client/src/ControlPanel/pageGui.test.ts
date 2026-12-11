import { describe, expect, it } from "vitest";

import type {
  GuiCheckboxMessage,
  RegisterCommandMessage,
} from "../WebsocketMessages";
import { createGuiState } from "./GuiState";
import { pageCommands, pageGuiRoot, selectedPageGuiRoot } from "./pageGui";

function checkbox(uuid: string, containerUuid: string): GuiCheckboxMessage {
  return {
    type: "GuiCheckboxMessage",
    uuid,
    container_uuid: containerUuid,
    value: false,
    props: {
      order: 0,
      label: uuid,
      hint: null,
      disabled: false,
      visible: true,
    },
  };
}

function command(uuid: string, containerUuid: string): RegisterCommandMessage {
  return {
    type: "RegisterCommandMessage",
    uuid,
    container_uuid: containerUuid,
    props: {
      label: uuid,
      description: null,
      hotkey: null,
      modifier: null,
      _icon_html: null,
      disabled: false,
    },
  };
}

describe("page GUI roots", () => {
  it("selects the active page's root, and none before a page is chosen", () => {
    expect(selectedPageGuiRoot({ activePageId: null })).toBeNull();
    expect(selectedPageGuiRoot({ activePageId: "analysis" })).toBe(
      pageGuiRoot("analysis"),
    );
    // Distinct pages, even ones whose IDs look alike, never share a root.
    expect(pageGuiRoot("default")).not.toBe(pageGuiRoot("Default"));
  });

  it("keeps each page's top-level controls under its own root", () => {
    const gui = createGuiState();
    gui.actions.applyMessages([
      checkbox("main-control", pageGuiRoot("default")),
      checkbox("analysis-control", pageGuiRoot("analysis")),
    ]);
    const containers = gui.store.get().guiUuidSetFromContainerUuid;

    expect(containers[pageGuiRoot("default")]).toEqual({
      "main-control": true,
    });
    expect(containers[pageGuiRoot("analysis")]).toEqual({
      "analysis-control": true,
    });
    // A page without controls has no members, like an empty GUI.
    expect(containers[pageGuiRoot("empty")]).toBeUndefined();

    gui.actions.applyMessages([
      { type: "GuiRemoveMessage", uuid: "analysis-control", removed_uuids: [] },
    ]);
    expect(
      gui.store.get().guiUuidSetFromContainerUuid[pageGuiRoot("analysis")],
    ).toBeUndefined();
  });

  it("lists only the selected page's commands", () => {
    const commands = {
      save: command("save", pageGuiRoot("default")),
      rerun: command("rerun", pageGuiRoot("analysis")),
    };

    expect(Object.keys(pageCommands(commands, pageGuiRoot("default")))).toEqual(
      ["save"],
    );
    expect(
      Object.keys(pageCommands(commands, pageGuiRoot("analysis"))),
    ).toEqual(["rerun"]);
    expect(pageCommands(commands, pageGuiRoot("empty"))).toEqual({});
    expect(pageCommands(commands, null)).toEqual({});
  });
});
