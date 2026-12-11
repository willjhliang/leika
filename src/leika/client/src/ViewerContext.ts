import React from "react";

import type { ClientSettings } from "./ClientSettings";
import type { GuiSession } from "./ControlPanel/GuiState";
import type { FileDownloads } from "./fileDownload";
import type { FileUploads } from "./fileUpload";
import type { Store } from "./store";
import type { VideoPlaybackRegistry } from "./viewport/videoPlayback";
import type { ViewportSession } from "./viewport/ViewportState";
import type { Message } from "./WebsocketMessages";

export type MessageSender = (message: Message) => void;

/** Transport state that the live connection replaces as it reconnects. */
export type ViewerMutable = {
  /** Sends on the current connection; replaced on every connect. */
  sendMessage: MessageSender;
  downloads: FileDownloads;
  uploads: FileUploads;
};

/** One viewer: Leika's GUI, its pane workspace, and their transport. */
export type ViewerContextContents = {
  /** The WebSocket endpoint this page connects to. */
  server: string;
  videoPlayback: VideoPlaybackRegistry;
  useGui: GuiSession["store"];
  useGuiConfig: GuiSession["configStore"];
  guiActions: GuiSession["actions"];
  useViewport: ViewportSession["store"];
  viewportActions: ViewportSession["actions"];
  /** The browser's display preferences; setting one stores it. */
  useSettings: Store<ClientSettings>;
  mutable: { current: ViewerMutable };
};

export function warnDisconnectedSend(message: Message): void {
  console.warn(`Cannot send ${message.type}: WebSocket is not connected.`);
}

export const ViewerContext = React.createContext<ViewerContextContents | null>(
  null,
);

/** The current viewer, failing at the component boundary if it is absent. */
export function useViewer(): ViewerContextContents {
  const viewer = React.useContext(ViewerContext);
  if (viewer === null)
    throw new Error("useViewer must be used within ViewerContext.Provider");
  return viewer;
}
