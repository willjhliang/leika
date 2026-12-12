import * as React from "react";

import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { cn } from "@/lib/utils";
import { useGuiComponent } from "../ControlPanel/GuiComponentContext";
import type { GuiTab } from "../ControlPanel/GuiState";
import { useViewer } from "../ViewerContext";
import { GuiTabGroupMessage } from "../WebsocketMessages";
import { IconHtml } from "./common";
import { HoverScrollText } from "./HoverScrollText";

const NO_TABS: GuiTab[] = [];

/** A strip of tabs over their containers, every tab's contents kept mounted
 * so renderers and half-typed values survive a switch. The strip wraps rather
 * than scrolls, so no tab hides behind an edge; `h-auto!` beats the one-line
 * height the tabs root sets. */
export default function TabGroupComponent({ uuid }: GuiTabGroupMessage) {
  const { GuiContainer } = useGuiComponent();
  const tabs = useViewer().useGui(
    (state) => state.tabsFromGroupUuid[uuid] ?? NO_TABS,
  );
  // Derived, so when the server drops the selected tab the first takes over
  // on the same render.
  const [selected, setSelected] = React.useState<string | null>(null);
  const active = tabs.some((tab) => tab.uuid === selected)
    ? selected
    : (tabs[0]?.uuid ?? null);
  if (active === null) return null;
  return (
    <Tabs value={active} onValueChange={(next) => setSelected(String(next))}>
      <TabsList
        className="h-auto! w-full min-w-0 flex-wrap justify-start"
        data-leika-tabs-list
      >
        {tabs.map((tab) => (
          <TabsTrigger
            key={tab.uuid}
            value={tab.uuid}
            // A lone tab takes the row; in a crowd none hogs the strip.
            className={cn(
              "min-w-0 flex-auto",
              tabs.length > 1 ? "max-w-[min(100%,14rem)]" : "max-w-full",
            )}
            data-leika-tab
          >
            {tab.props._icon_html !== null && (
              <IconHtml html={tab.props._icon_html} />
            )}
            <HoverScrollText>{tab.props.label}</HoverScrollText>
          </TabsTrigger>
        ))}
      </TabsList>
      {tabs.map((tab) => (
        // Not a Tab stop of its own: the controls inside are.
        <TabsContent value={tab.uuid} key={tab.uuid} keepMounted tabIndex={-1}>
          <GuiContainer containerUuid={tab.uuid} />
        </TabsContent>
      ))}
    </Tabs>
  );
}
