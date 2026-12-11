import { Tabs } from "@base-ui/react/tabs";
import React from "react";

import { HoverScrollText } from "./components/HoverScrollText";
import { cn } from "./lib/utils";
import { useViewer } from "./ViewerContext";

interface PageTab {
  pageId: string;
  name: string;
}

function samePageTabs(
  left: readonly PageTab[],
  right: readonly PageTab[],
): boolean {
  return (
    left.length === right.length &&
    left.every(
      (tab, index) =>
        tab.pageId === right[index].pageId && tab.name === right[index].name,
    )
  );
}

/** The pages as tabs across the top of the canvas, shown only when there is
 * more than one. Focus alone does not switch pages, since a switch replays
 * the page from the server; Enter or Space does. */
export function PageTabs({
  startInset,
  endInset,
}: {
  /** Room to leave at either end of the bar, such as for a collapsed control
   * panel's header in that corner. */
  startInset: number;
  endInset: number;
}) {
  const viewer = useViewer();
  const activePageId = viewer.useViewport((state) => state.activePageId);
  const tabs = viewer.useViewport(
    (state): PageTab[] =>
      state.pageOrder.flatMap((pageId) => {
        const page = state.pages[pageId];
        return page === undefined ? [] : [{ pageId, name: page.name }];
      }),
    samePageTabs,
  );
  const compact = viewer.useSettings((state) => state.paneStyle === "compact");
  const listRef = React.useRef<HTMLDivElement>(null);

  // A page chosen elsewhere, such as restored on reload, comes into view.
  React.useEffect(() => {
    listRef.current
      ?.querySelector("[data-active]")
      ?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [activePageId, tabs]);

  if (tabs.length <= 1) return null;
  return (
    <Tabs.Root
      value={activePageId}
      onValueChange={(next: string) => {
        if (next !== activePageId) viewer.viewportActions.setActivePage(next);
      }}
      className="shrink-0"
    >
      <Tabs.List
        ref={listRef}
        aria-label="Pages"
        data-leika-page-tabs
        // The tabs start where the pane cards below do.
        className={cn(
          "no-scrollbar flex items-center gap-1 overflow-x-auto",
          compact ? "h-8" : "h-10",
        )}
        style={{
          paddingLeft: `max(var(--leika-pane-gap), ${startInset}px)`,
          paddingRight: `max(var(--leika-pane-gap), ${endInset}px)`,
        }}
      >
        {tabs.map((tab) => (
          <Tabs.Tab
            key={tab.pageId}
            value={tab.pageId}
            data-leika-page-tab={tab.pageId}
            className={cn(
              "inline-flex max-w-60 min-w-0 shrink-0 items-center text-sm text-muted-foreground outline-none transition-[background-color,color,box-shadow] duration-150 ease-out select-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50 not-data-active:hover:bg-muted motion-reduce:transition-none dark:not-data-active:hover:bg-muted/50 data-active:bg-card data-active:font-medium data-active:text-foreground data-active:shadow-(--leika-shadow-raised)",
              compact ? "h-6 rounded-md px-2" : "h-7 rounded-lg px-3",
            )}
          >
            {/* An invisible copy at the active weight keeps the tab's width
                when it is chosen. */}
            <span
              data-label={tab.name}
              className="grid min-w-0 after:invisible after:col-start-1 after:row-start-1 after:h-0 after:truncate after:font-medium after:content-[attr(data-label)]"
            >
              <HoverScrollText className="col-start-1 row-start-1">
                {tab.name}
              </HoverScrollText>
            </span>
          </Tabs.Tab>
        ))}
      </Tabs.List>
    </Tabs.Root>
  );
}
