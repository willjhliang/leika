// @refresh reset
import "./index.css";

import React from "react";

import { CommandPalette } from "./CommandPalette";
import BottomPanel from "./ControlPanel/BottomPanel";
import { ControlPanelFrame } from "./ControlPanel/ControlPanelFrame";
import {
  ControlPanelContext,
  useControlPanelSession,
  useDockedWidth,
} from "./ControlPanel/controlPanelLayout";
import { FilePreviewHost } from "./components/FilePreviewDialog";
import { LeikaModal } from "./Modal";
import { websocketServer } from "./SearchParamsUtils";
import { useViewer } from "./ViewerContext";
import { ViewerProvider } from "./ViewerProvider";
import { WebsocketMessageProducer } from "./WebsocketInterface";
import { Toaster } from "./components/ui/toast";
import { TooltipProvider } from "./components/ui/tooltip";
import { useAccentColor } from "./hooks/useAccentColor";
import { useColorScheme, type ColorScheme } from "./hooks/useColorScheme";
import { useMobileView } from "./hooks/useMediaQuery";
import { PageTabs } from "./PageTabs";
import { ViewportWorkspace } from "./viewport/ViewportWorkspace";

export function Root() {
  return (
    <ViewerProvider server={websocketServer(window.location.href)}>
      <ViewerContents>
        <WebsocketMessageProducer />
      </ViewerContents>
    </ViewerProvider>
  );
}

/** Put the scheme on `<html>`, where `index.css` and portals read it,
 * without animating every transition through the change. */
function useDocumentColorScheme(scheme: ColorScheme): void {
  React.useLayoutEffect(() => {
    const root = document.documentElement;
    const pause = document.createElement("style");
    pause.textContent = "*,*::before,*::after{transition:none!important}";
    document.head.appendChild(pause);
    root.classList.toggle("dark", scheme === "dark");
    root.style.colorScheme = scheme;
    // Tints the browser's own chrome to continue the app's window chrome.
    const meta = document.querySelector<HTMLMetaElement>(
      'meta[name="theme-color"]',
    );
    if (meta !== null)
      meta.content = getComputedStyle(root)
        .getPropertyValue("--background")
        .trim();
    setTimeout(() => pause.remove(), 1);
  }, [scheme]);
}

function ViewerContents({ children }: { children: React.ReactNode }) {
  const viewer = useViewer();
  const controlPanel = useControlPanelSession();
  useAccentColor(viewer.useSettings((state) => state.accentColor));
  useDocumentColorScheme(useColorScheme());

  return (
    <TooltipProvider delay={500}>
      <ControlPanelContext.Provider value={controlPanel}>
        {children}
        <LeikaModal />
        <FilePreviewHost />
        <CommandPalette />
        <AppLayout />
      </ControlPanelContext.Provider>
    </TooltipProvider>
  );
}

function AppLayout() {
  const mobile = useMobileView();
  return (
    <div className="relative flex size-full overflow-hidden">
      <DockedToaster mobile={mobile} />
      <div className="relative h-full flex-1 overflow-hidden bg-background">
        {/* The panel sits beside the canvas rather than around it, so moving
            it, or switching to the phone's sheet, never remounts the
            workspace. */}
        <CanvasInset mobile={mobile}>
          <ViewportWorkspace />
        </CanvasInset>
        {!mobile && <ControlPanelFrame />}
      </div>
      {mobile && <BottomPanel />}
    </div>
  );
}

/** The page tabs and the workspace, clear of a docked panel. The workspace
 * comes in as children, so resizing the panel re-renders only this frame. */
function CanvasInset({
  mobile,
  children,
}: {
  mobile: boolean;
  children: React.ReactNode;
}) {
  const left = useDockedWidth("left", false, mobile);
  const right = useDockedWidth("right", false, mobile);
  return (
    <div className="absolute inset-y-0 flex flex-col" style={{ left, right }}>
      <PageTabs
        startInset={useDockedWidth("left", true, mobile)}
        endInset={useDockedWidth("right", true, mobile)}
      />
      <div className="relative min-h-0 flex-1">{children}</div>
    </div>
  );
}

/** Toasts sit on the left, clear of a left-docked panel. */
function DockedToaster({ mobile }: { mobile: boolean }) {
  const left = useDockedWidth("left", false, mobile);
  return (
    <Toaster
      limit={10}
      style={{
        left: `calc(${left}px + 1rem)`,
        right: "auto",
        marginInline: 0,
        width: `min(24rem, calc(100vw - ${left}px - 2rem))`,
      }}
    />
  );
}
