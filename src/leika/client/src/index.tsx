import ReactDOM from "react-dom/client";
import { Root } from "./App";
import { createClientSettings } from "./ClientSettings";
import { createGuiState } from "./ControlPanel/GuiState";
import { FileDownloads } from "./fileDownload";
import { FileUploads } from "./fileUpload";
import { websocketServer } from "./SearchParamsUtils";
import {
  type ViewerContextContents,
  warnDisconnectedSend,
} from "./ViewerContext";
import { VideoPlaybackRegistry } from "./viewport/videoPlayback";
import { createViewportState } from "./viewport/ViewportState";
import { applyPageMessages, connectViewer } from "./WebsocketInterface";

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

// The page's one viewer connects before the first render, so the socket's
// handshake overlaps that render; it lives as long as the page.
const viewer = createViewer(websocketServer(window.location.href));
applyPageMessages(viewer, window.location.href);
connectViewer(viewer);

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <Root viewer={viewer} />,
);
