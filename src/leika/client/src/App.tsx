// @refresh reset
import "./index.css";

import React from "react";
import { createPortal } from "react-dom";

import { CommandPalette } from "./CommandPalette";
import BottomPanel from "./ControlPanel/BottomPanel";
import { ControlPanelContents } from "./ControlPanel/ControlPanel";
import { ControlPanelFrame } from "./ControlPanel/ControlPanelFrame";
import {
  ControlPanelContext,
  useControlPanelSession,
  SHEET_HEIGHT,
  SHEET_SETTLE,
  sheetTransform,
  useDockedWidth,
  useSheetOpen,
} from "./ControlPanel/controlPanelLayout";
import { accentForeground } from "./components/colorUtils";
import { FilePreviewHost } from "./components/FilePreviewDialog";
import { createClientSettings, type Style } from "./ClientSettings";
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
import { applyPageMessages, connectViewer } from "./WebsocketInterface";
import { Toaster } from "./components/ui/toast";
import { TooltipProvider } from "./components/ui/tooltip";
import { useColorScheme, type ColorScheme } from "./hooks/useColorScheme";
import { useMediaQuery } from "./hooks/useMediaQuery";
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
  const [viewer] = React.useState(() => {
    const viewer = createViewer(websocketServer(window.location.href));
    applyPageMessages(viewer, window.location.href);
    return viewer;
  });
  React.useEffect(() => {
    const { videoPlayback, useViewport, mutable } = viewer;
    const disconnect = connectViewer(viewer);
    const reconcileVideos = () => videoPlayback.reconcile(useViewport.get());
    reconcileVideos();
    const unsubscribe = useViewport.subscribe(reconcileVideos);
    document.addEventListener("visibilitychange", reconcileVideos);
    const stopReporting = reportVideoTimelines(
      viewer.useGui,
      useViewport,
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
    <ViewerContext value={viewer}>
      <ViewerContents />
    </ViewerContext>
  );
}

/** Put the scheme, accent and style on `<html>`, where `index.css` and
 * portals read them, before any component's effects read them back. Inline,
 * the accent outranks both schemes' `--primary` pair. */
function useDocumentTheme(
  scheme: ColorScheme,
  accent: string | null,
  style: Style,
): void {
  React.useLayoutEffect(() => {
    const root = document.documentElement;
    withoutTransitions(() => {
      root.classList.toggle("dark", scheme === "dark");
      root.style.colorScheme = scheme;
    });
    // Tints the browser's own chrome to continue the app's window chrome.
    const meta = document.querySelector<HTMLMetaElement>(
      'meta[name="theme-color"]',
    );
    if (meta !== null)
      meta.content = getComputedStyle(root)
        .getPropertyValue("--background")
        .trim();
  }, [scheme]);
  React.useLayoutEffect(() => {
    const root = document.documentElement.style;
    if (accent === null) {
      root.removeProperty("--primary");
      root.removeProperty("--primary-foreground");
    } else {
      root.setProperty("--primary", accent);
      root.setProperty("--primary-foreground", accentForeground(accent));
    }
  }, [accent]);
  React.useLayoutEffect(() => {
    withoutTransitions(() => {
      document.documentElement.dataset.leikaStyle = style;
    });
  }, [style]);
}

/** Restyle the page at once rather than animating every transition through
 * the change. Children's layout effects may already have computed the old
 * styles, as on the first render, so the new ones are computed while
 * transitions take no time. Zero durations start no transitions but leave
 * running ones to finish: a popup closing through the change unmounts only
 * when its fade ends, and a cancelled fade would leave it on the page. */
function withoutTransitions(change: () => void): void {
  const pause = document.createElement("style");
  pause.textContent =
    "*,*::before,*::after{transition-duration:0s!important;transition-delay:0s!important}";
  document.head.appendChild(pause);
  change();
  void document.body.offsetHeight;
  pause.remove();
}

function ViewerContents() {
  const viewer = useViewer();
  const controlPanel = useControlPanelSession();
  useDocumentTheme(
    useColorScheme(),
    viewer.useSettings((state) => state.accentColor),
    viewer.useSettings((state) => state.style),
  );

  return (
    <TooltipProvider delay={500}>
      <ControlPanelContext value={controlPanel}>
        <LeikaModal />
        <FilePreviewHost />
        <CommandPalette />
        <AppLayout />
      </ControlPanelContext>
    </TooltipProvider>
  );
}

function AppLayout() {
  // Below this width the control panel becomes a bottom sheet.
  const mobile = useMediaQuery("(max-width: 36em)");
  const toasts = React.useRef<HTMLDivElement>(null);
  const [contents] = React.useState(() => document.createElement("div"));
  return (
    <div className="relative flex size-full overflow-clip">
      <DockedToaster mobile={mobile} viewportRef={toasts} />
      {/* Clipped, not hidden: focus in a panel that hangs below the window
          must not scroll the canvas. */}
      <div className="relative h-full flex-1 overflow-clip bg-background">
        {/* The panel sits beside the canvas rather than around it, so moving
            it, or switching to the phone's sheet, never remounts the
            workspace. It comes first, so Tab reaches it before any pane. */}
        {!mobile && <ControlPanelFrame contents={contents} />}
        <CanvasInset mobile={mobile}>
          <ViewportWorkspace />
        </CanvasInset>
      </div>
      {mobile && <BottomPanel toasts={toasts} contents={contents} />}
      {/* Every page's generated GUI, rendered once into `contents` for the
          viewer's life. Whichever panel chrome shows, the desktop panel or
          the phone's sheet, holds `contents` (`useHoldPanelContents`), so
          crossing between them moves the controls instead of remounting
          them. Rendered after the chrome, so the contents mount in the
          document. */}
      {createPortal(<ControlPanelContents />, contents)}
    </div>
  );
}

/** The workspace, the page's main landmark, clear of a docked panel, and on
 * a phone of the folded sheet; the open sheet is raised over it. It comes in
 * as children, so resizing the panel re-renders only this frame. */
function CanvasInset({
  mobile,
  children,
}: {
  mobile: boolean;
  children: React.ReactNode;
}) {
  const left = useDockedWidth("left", mobile);
  const right = useDockedWidth("right", mobile);
  const bottom = mobile ? "var(--leika-panel-header)" : 0;
  return (
    <main
      aria-label="Workspace"
      className="absolute top-0"
      style={{ left, right, bottom }}
    >
      {children}
    </main>
  );
}

/** Toasts sit at the bottom left, clear of a left-docked panel, and on a
 * phone above the sheet, riding its top edge as it moves. */
function DockedToaster({
  mobile,
  viewportRef,
}: {
  mobile: boolean;
  viewportRef: React.Ref<HTMLDivElement>;
}) {
  const left = useDockedWidth("left", mobile);
  const sheetOpen = useSheetOpen();
  return (
    <Toaster
      limit={10}
      viewportRef={viewportRef}
      className={mobile ? SHEET_SETTLE : undefined}
      style={{
        left: `calc(${left}px + 1rem)`,
        right: "auto",
        bottom: mobile ? `calc(${SHEET_HEIGHT} + 1rem)` : undefined,
        transform: mobile ? sheetTransform(sheetOpen) : undefined,
        marginInline: 0,
        width: `min(24rem, calc(100vw - ${left}px - 2rem))`,
      }}
    />
  );
}
