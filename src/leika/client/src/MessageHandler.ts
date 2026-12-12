import {
  isGuiStateMessage,
  type GuiStateMessage,
} from "./ControlPanel/GuiState";
import { handleFileDownloadMessage } from "./fileDownload";
import {
  cancelPendingFilePreview,
  receiveFilePreviewImage,
  receiveFilePreviewReady,
  receiveFilePreviewText,
} from "./filePreview";
import { setPlotlyRuntimeUrl } from "./hooks/usePlotlyRenderer";
import {
  dismissNotification,
  showNotification,
  updateNotification,
} from "./notifications";
import { type Persisted, persisted } from "./utils/persisted";
import type { ViewerContextContents } from "./ViewerContext";
import type { Message, ThemeConfigurationMessage } from "./WebsocketMessages";

type ConfiguredTheme = ThemeConfigurationMessage["theme"];
const THEMES: readonly ConfiguredTheme[] = ["auto", "light", "dark"];

/** The theme each workspace last configured, as this browser last saw it,
 * kept per page so that a change another tab already recorded still reaches
 * this one. */
const seenThemes = new Map<string, Persisted<ConfiguredTheme>>();

/** Set the viewer's Theme setting, the one Settings sets, from a configured
 * theme when this browser first sees it and again when Python changes it.
 * A reload or reconnect replays the same theme, so the viewer's own choice
 * stays. */
function applyConfiguredTheme(
  viewer: ViewerContextContents,
  theme: ConfiguredTheme,
): void {
  const { workspaceId } = viewer.useGui.get();
  if (workspaceId === null) return;
  const key = `leika.configured-theme:${viewer.server}:${workspaceId}`;
  let seen = seenThemes.get(key);
  if (seen === undefined) {
    seen = persisted(key, (stored) =>
      THEMES.includes(stored as ConfiguredTheme)
        ? (stored as ConfiguredTheme)
        : null,
    );
    seenThemes.set(key, seen);
  }
  if (seen.get() === theme) return;
  seen.set(theme);
  if (theme !== null)
    viewer.useSettings.set({
      darkMode: theme === "auto" ? null : theme === "dark",
    });
}

/** Apply server messages in order. GUI messages commit as one transaction,
 * in order among themselves; no other message reads GUI state. */
export function handleMessages(
  viewer: ViewerContextContents,
  messages: readonly Message[],
): void {
  const guiMessages: GuiStateMessage[] = [];
  for (const message of messages) {
    if (isGuiStateMessage(message)) guiMessages.push(message);
    else
      try {
        handleMessage(viewer, message);
      } catch (error) {
        console.error(
          `Failed to process Leika message '${message.type}':`,
          error,
        );
      }
  }
  viewer.guiActions.applyMessages(guiMessages);
}

function handleMessage(viewer: ViewerContextContents, message: Message): void {
  const { viewportActions: viewport, guiActions, mutable } = viewer;
  const { downloads, uploads } = mutable.current;
  switch (message.type) {
    case "WorkspaceConfigurationMessage":
      viewer.useGui.set({ workspaceId: message.workspace_id });
      return viewport.setPersistenceWorkspace(message.workspace_id);
    case "PageCreateMessage":
      return viewport.addPage(
        message.page_id,
        message.name,
        message.is_default,
      );
    case "PageUpdateMessage":
      return viewport.updatePage(message.page_id, message.name);
    case "PageCatalogMessage":
      return viewport.finishPageCatalog(message.page_ids);
    case "PageStreamBeginMessage":
      return viewport.beginPageStream(message.page_id, message.generation);
    case "PageStreamReadyMessage":
      return viewport.finishPageStream(message.page_id, message.generation);
    case "ThemeConfigurationMessage":
      guiActions.setTheme(message);
      return applyConfiguredTheme(viewer, message.theme);
    case "PlotlyRuntimeMessage":
      return setPlotlyRuntimeUrl(viewer.server, message.url);
    case "NotificationShowMessage":
      return showNotification(message.uuid, message.props);
    case "NotificationUpdateMessage":
      return updateNotification(message.uuid, message.props);
    case "RemoveNotificationMessage":
      return dismissNotification(message.uuid);
    case "GuiPreviewReadyMessage":
      return receiveFilePreviewReady(message);
    case "GuiPreviewImageMessage":
      return receiveFilePreviewImage(message);
    case "GuiPreviewTextMessage":
      return receiveFilePreviewText(message);
    case "GuiPreviewCancelMessage":
      return cancelPendingFilePreview(message.uuid);
    case "ViewportPaneMessage":
    case "ViewportEmptyMessage":
    case "ViewportImageMessage":
    case "ViewportMatplotlibMessage":
    case "ViewportPlotlyMessage":
    case "ViewportVideoMessage":
    case "ViewportViserMessage":
      return viewport.addPane(message);
    case "ViewportPaneUpdateMessage":
      return viewport.updatePane(
        message.page_id,
        message.pane_id,
        message.updates,
      );
    case "ViewportPaneRemoveMessage":
      return viewport.removePane(message.page_id, message.pane_id);
    case "ViewportPaneSnapshotMessage":
      return viewport.setPaneSnapshot(message.page_id, message.pane_ids);
    case "FileTransferAbort":
      // Abort is bidirectional. An active upload gets first claim on its
      // client-generated transfer ID; otherwise it belongs to a download.
      if (uploads.acceptAbort(message)) return;
      return handleFileDownloadMessage(message, downloads, viewer.server);
    case "FileTransferStartDownload":
    case "FileTransferPart":
      return handleFileDownloadMessage(message, downloads, viewer.server);
    case "FileTransferPartAck": {
      const componentId = uploads.acceptAck(message);
      if (componentId !== null)
        guiActions.updateUploadState({
          componentId,
          transferUuid: message.transfer_uuid,
          uploadedBytes: message.transferred_bytes,
          totalBytes: message.total_bytes,
        });
      return;
    }
    default:
      console.warn("Ignored unsupported Leika message:", message);
  }
}
