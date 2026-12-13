import { CommandIcon } from "lucide-react";
import React from "react";

import { commandPalette } from "../commandHotkeys";
import { HoverScrollText } from "../components/HoverScrollText";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../components/ui/select";
import { cn } from "../lib/utils";
import { shallowArrayEqual } from "../utils/shallowArrayEqual";
import { isMac } from "../utils/platform";
import { useViewer } from "../ViewerContext";
import GeneratedGuiContainer from "./Generated";
import { HEADER_CONTROL_CLASS, SHELL_FOCUS_RING } from "./headerControl";
import {
  pageGuiRoot,
  selectedPageGuiRoot,
  useSelectedPageCommands,
} from "./GuiState";
import { HeaderIconButton, LeikaMark, SettingsButton } from "./PanelPopouts";

/** Every page's generated GUI, with only the selected page's shown. The
 * others stay mounted, so a page switch keeps folders and half-typed fields
 * as they were. A reconnect's retained GUI is inert. Memoized, as is
 * the header: the panel's frame renders on every step of a move or resize,
 * which changes neither. */
export const ControlPanelContents = React.memo(function ControlPanelContents() {
  const { useGui, useViewport } = useViewer();
  const pageOrder = useViewport((state) => state.pageOrder);
  const selected = useViewport(selectedPageGuiRoot);
  const retained = useGui((state) => state.replay === "retained");
  return (
    // Tabular figures, so a live number does not move the text around it.
    <div className="tabular-nums" data-leika-generated-gui>
      {pageOrder.map((pageId) => (
        <div
          key={pageId}
          hidden={pageGuiRoot(pageId) !== selected}
          inert={retained}
        >
          <GeneratedGuiContainer containerUuid={pageGuiRoot(pageId)} />
        </div>
      ))}
    </div>
  );
});

/** Set close to Leika's mark, as a title is to its app's: no header gap, so
 * the name sits the mark's 4px inset plus its own 8px, 12px, from the mark,
 * and the page menu's pill 4px from it. */
const PAGE_TITLE_PLACE = "-ml-1.5 min-w-0 shrink";

/** The active page: its name while it is the only page, or a pill that opens
 * the list of pages. Choosing one replays it from the server. */
function PageMenu() {
  const viewer = useViewer();
  const activePageId = viewer.useViewport((state) => state.activePageId);
  const pageOrder = viewer.useViewport((state) => state.pageOrder);
  const names = viewer.useViewport(
    (state) => state.pageOrder.map((pageId) => state.pages[pageId]?.name),
    shallowArrayEqual,
  );
  const items = pageOrder.flatMap((pageId, index) =>
    names[index] === undefined ? [] : [{ value: pageId, label: names[index] }],
  );
  if (items.length === 0) return null;
  if (items.length === 1) {
    return (
      <HoverScrollText
        className={cn(
          PAGE_TITLE_PLACE,
          "pl-2 text-sm font-normal text-foreground",
        )}
        data-leika-page-title
      >
        {items[0].label}
      </HoverScrollText>
    );
  }
  const activeName =
    items.find((item) => item.value === activePageId)?.label ?? "";
  return (
    // One header item: the select keeps a hidden input beside its trigger.
    <span className={cn(PAGE_TITLE_PLACE, "inline-flex")}>
      <Select
        items={items}
        value={activePageId}
        onValueChange={(next) => {
          if (next !== null && next !== activePageId) {
            viewer.viewportActions.setActivePage(next);
          }
        }}
      >
        <SelectTrigger
          aria-label={`Page: ${activeName}`}
          variant="ghost"
          className={cn(
            HEADER_CONTROL_CLASS,
            "max-w-full min-w-0 gap-1.5 px-2 font-normal text-foreground",
          )}
          data-leika-page-menu
        >
          <SelectValue className="block! min-w-0">
            <HoverScrollText>{activeName}</HoverScrollText>
          </SelectValue>
        </SelectTrigger>
        {/* Always below the pill, so a page switch never moves the menu. */}
        <SelectContent align="start" alignItemWithTrigger={false}>
          {items.map((item) => (
            <SelectItem key={item.value} value={item.value}>
              {item.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </span>
  );
}

/** The header row of both panel chromes, after Rex's title bar: Leika's
 * mark, which shows the connection, and the page menu, then the round icon
 * buttons at the far end, then any of the chrome's own. Popouts align to its
 * edge on their trigger's side. */
export const PanelHeader = React.memo(function PanelHeader({
  fold,
  children,
}: {
  /** The desktop panel's collapsed state, which a click on the header
   * toggles; from the keyboard, its empty surface is a button. */
  fold?: {
    collapsed: boolean;
    onToggle: () => void;
    ref: React.Ref<HTMLSpanElement>;
  };
  children?: React.ReactNode;
}) {
  const hasCommands = Object.keys(useSelectedPageCommands()).length > 0;
  return (
    <div
      className="flex min-w-0 flex-1 items-center gap-1.5 self-stretch"
      data-leika-panel-header
    >
      <LeikaMark />
      <PageMenu />
      {/* Title-bar surface, so dragging and folding the panel need no aim. */}
      <span
        className={cn(
          "min-w-2 flex-1 self-stretch rounded-full",
          SHELL_FOCUS_RING,
        )}
        data-leika-panel-drag-space
        {...(fold === undefined
          ? { "aria-hidden": true }
          : {
              ref: fold.ref,
              role: "button",
              tabIndex: 0,
              "aria-label": fold.collapsed
                ? "Expand controls"
                : "Collapse controls",
              "aria-expanded": !fold.collapsed,
              onKeyDown: (event: React.KeyboardEvent) => {
                if (event.key !== "Enter" && event.key !== " ") return;
                event.preventDefault();
                fold.onToggle();
              },
            })}
      />
      {hasCommands && (
        <HeaderIconButton
          aria-label="Command palette"
          hint={`Command palette (${isMac ? "⌘K" : "Ctrl+K"})`}
          onClick={commandPalette.open}
          data-leika-command-palette-trigger
        >
          <CommandIcon />
        </HeaderIconButton>
      )}
      <SettingsButton />
      {children}
    </div>
  );
});
