import { CommandIcon } from "lucide-react";
import type React from "react";

import { commandPalette } from "../commandHotkeys";
import { HoverScrollText } from "../components/HoverScrollText";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../components/ui/select";
import { cn } from "../lib/utils";
import { shallowArrayEqual } from "../utils/shallowArrayEqual";
import { isMac } from "../utils/platform";
import { useViewer } from "../ViewerContext";
import GeneratedGuiContainer from "./Generated";
import { HEADER_CONTROL_CLASS } from "./headerControl";
import {
  pageGuiRoot,
  selectedPageGuiRoot,
  useSelectedPageCommands,
} from "./GuiState";
import {
  ConnectionBadge,
  HeaderIconButton,
  SettingsButton,
} from "./PanelPopouts";

/** Every page's generated GUI, with only the selected page's shown. The
 * others stay mounted, so a page switch keeps folders, tabs and half-typed
 * fields as they were. */
export function ControlPanelContents() {
  const { useViewport } = useViewer();
  const pageOrder = useViewport((state) => state.pageOrder);
  const selected = useViewport(selectedPageGuiRoot);
  return (
    <div data-leika-generated-gui>
      {pageOrder.map((pageId) => (
        <div key={pageId} hidden={pageGuiRoot(pageId) !== selected}>
          <GeneratedGuiContainer containerUuid={pageGuiRoot(pageId)} />
        </div>
      ))}
    </div>
  );
}

/** Where Leika's mark leads. */
const DOCS_URL = "https://willjhliang.github.io/leika/";

/** Leika's bloom, from the page's favicon so the mark has one copy: a round
 * button that opens the documentation. */
function LeikaMark() {
  const icon = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
  if (icon === null) return null;
  return (
    <HeaderIconButton
      aria-label="Leika documentation"
      title="Leika documentation"
      nativeButton={false}
      role="link"
      render={<a href={DOCS_URL} target="_blank" rel="noreferrer" />}
      // The header drags and folds the panel from `pointerdown`.
      onPointerDown={(event) => event.stopPropagation()}
      data-leika-logo
    >
      <img
        src={icon.href}
        alt=""
        draggable={false}
        className="size-[calc(var(--leika-header-control)*0.64)]"
      />
    </HeaderIconButton>
  );
}

/** The active page: its name while it is the only page, or a pill that opens
 * the list of pages. Choosing one replays it from the server. */
function PageSelector() {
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
        className="min-w-0 shrink pl-1 text-sm font-medium text-foreground"
        data-leika-page-title
      >
        {items[0].label}
      </HoverScrollText>
    );
  }
  const activeName =
    items.find((item) => item.value === activePageId)?.label ?? "";
  return (
    // The header drags and folds the panel from `pointerdown`.
    <span
      className="inline-flex min-w-0 shrink"
      onPointerDown={(event) => event.stopPropagation()}
    >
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
            "max-w-full min-w-0 gap-1.5 pr-2 pl-2.5 font-medium text-foreground focus-visible:ring-2 focus-visible:ring-ring/50",
          )}
          data-leika-page-selector
        >
          <SelectValue className="block! min-w-0">
            <HoverScrollText>{activeName}</HoverScrollText>
          </SelectValue>
        </SelectTrigger>
        {/* Always below the pill, so a page switch never moves the menu. */}
        <SelectContent align="start" alignItemWithTrigger={false}>
          <SelectGroup>
            {items.map((item) => (
              <SelectItem key={item.value} value={item.value}>
                {item.label}
              </SelectItem>
            ))}
          </SelectGroup>
        </SelectContent>
      </Select>
    </span>
  );
}

/** The header row of both panel chromes, after Rex's title bar: Leika's
 * mark and the page selector, then the connection status and the round icon
 * buttons at the far end, then any of the chrome's own. Popouts align to its
 * end. */
export function PanelHeader({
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
      <PageSelector />
      {/* Title-bar surface, so dragging and folding the panel need no aim. */}
      <span
        className="min-w-2 flex-1 self-stretch rounded-full outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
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
      <ConnectionBadge />
      {hasCommands && (
        <HeaderIconButton
          aria-label="Command palette"
          title={`Command palette (${isMac ? "⌘K" : "Ctrl+K"})`}
          // The header drags and folds the panel from `pointerdown`.
          onPointerDown={(event) => event.stopPropagation()}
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
}
