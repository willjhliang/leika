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
import { accentForeground } from "./components/colorUtils";
import { FilePreviewHost } from "./components/FilePreviewDialog";
import { createClientSettings } from "./ClientSettings";
import { createGuiState } from "./ControlPanel/GuiState";
import { FileDownloads } from "./fileDownload";
import { FileUploads } from "./fileUpload";
import { LeikaModal } from "./Modal";
import { websocketServer } from "./SearchParamsUtils";
import {
  useViewer,
  ViewerContext,
  type ViewerContextContents,
  warnDisconnectedSend,
} from "./ViewerContext";
import { connectViewer } from "./WebsocketInterface";
import { Toaster } from "./components/ui/toast";
import { TooltipProvider } from "./components/ui/tooltip";
import { useColorScheme, type ColorScheme } from "./hooks/useColorScheme";
import { useMediaQuery } from "./hooks/useMediaQuery";
import { PageTabs } from "./PageTabs";
import { VideoPlaybackRegistry } from "./viewport/videoPlayback";
import { reportVideoTimelines } from "./viewport/videoTimeline";
import { createViewportState } from "./viewport/ViewportState";
import { ViewportWorkspace } from "./viewport/ViewportWorkspace";

/** One viewer: its browser state and its transport resources. */
function createViewer(server: string): ViewerContextContents {
  const gui = createGuiState();
  const viewport = createViewportState();
  return {
    server,
    videoPlayback: new VideoPlaybackRegistry(),
    useGui: gui.store,
    useGuiConfig: gui.configStore,
    guiActions: gui.actions,
    useViewport: viewport.store,
    viewportActions: viewport.actions,
    useSettings: createClientSettings(),
    mutable: {
      current: {
        sendMessage: warnDisconnectedSend,
        downloads: new FileDownloads(),
        uploads: new FileUploads(),
      },
    },
  };
}

export function Root() {
  const [viewer] = React.useState(() =>
    createViewer(websocketServer(window.location.href)),
  );
  React.useEffect(() => {
    const { videoPlayback, useViewport, mutable } = viewer;
    const disconnect = connectViewer(viewer);
    const reconcileVideos = () => videoPlayback.reconcile(useViewport.get());
    reconcileVideos();
    const unsubscribe = useViewport.subscribe(reconcileVideos);
    document.addEventListener("visibilitychange", reconcileVideos);
    const stopReporting = reportVideoTimelines(
      viewer.useGui,
      videoPlayback,
      (message) => mutable.current.sendMessage(message),
    );
    return () => {
      stopReporting();
      unsubscribe();
      document.removeEventListener("visibilitychange", reconcileVideos);
      videoPlayback.dispose();
      disconnect();
    };
  }, [viewer]);
  return (
    <ViewerContext.Provider value={viewer}>
      <ViewerContents />
    </ViewerContext.Provider>
  );
}

/** Put the scheme and accent on `<html>`, where `index.css` and portals read
 * them. Inline, the accent outranks both schemes' `--primary` pair. */
function useDocumentTheme(scheme: ColorScheme, accent: string | null): void {
  React.useLayoutEffect(() => {
    const root = document.documentElement;
    // Switch schemes without animating every transition through the change.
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
  React.useEffect(() => {
    const { style } = document.documentElement;
    if (accent === null) {
      style.removeProperty("--primary");
      style.removeProperty("--primary-foreground");
    } else {
      style.setProperty("--primary", accent);
      style.setProperty("--primary-foreground", accentForeground(accent));
    }
  }, [accent]);
}

function ViewerContents() {
  const viewer = useViewer();
  const controlPanel = useControlPanelSession();
  useDocumentTheme(
    useColorScheme(),
    viewer.useSettings((state) => state.accentColor),
  );

  return (
    <TooltipProvider delay={500}>
      <ControlPanelContext.Provider value={controlPanel}>
        <LeikaModal />
        <FilePreviewHost />
        <CommandPalette />
        <AppLayout />
      </ControlPanelContext.Provider>
    </TooltipProvider>
  );
}

function AppLayout() {
  // Below this width the control panel becomes a bottom sheet.
  const mobile = useMediaQuery("(max-width: 36em)");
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
