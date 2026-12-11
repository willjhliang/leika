// AUTOMATICALLY GENERATED message interfaces, from Python dataclass definitions.
// This file should not be manually modified.
/** GuiFolderMessage(uuid: 'str', container_uuid: 'str', props: 'GuiFolderProps')
 *
 * (automatically generated)
 */
export interface GuiFolderMessage {
  type: "GuiFolderMessage";
  uuid: string;
  container_uuid: string;
  props: {
    order: number;
    label: string | null;
    visible: boolean;
    expand_by_default: boolean;
    popup: boolean;
  };
}
/** A container whose children's values are committed together, drawn as
 * one row that opens a popout.
 *
 * (automatically generated)
 */
export interface GuiFormMessage {
  type: "GuiFormMessage";
  uuid: string;
  container_uuid: string;
  props: {
    order: number;
    label: string | null;
    visible: boolean;
    mini: boolean;
  };
}
/** GuiHtmlMessage(uuid: 'str', container_uuid: 'str', props: 'GuiHtmlProps')
 *
 * (automatically generated)
 */
export interface GuiHtmlMessage {
  type: "GuiHtmlMessage";
  uuid: string;
  container_uuid: string;
  props: { order: number; content: string; visible: boolean };
}
/** GuiPlaybackMessage(uuid: 'str', container_uuid: 'str', props: 'GuiPlaybackProps')
 *
 * (automatically generated)
 */
export interface GuiPlaybackMessage {
  type: "GuiPlaybackMessage";
  uuid: string;
  container_uuid: string;
  props: {
    order: number;
    label: string | null;
    visible: boolean;
    disabled: boolean;
    time: number;
    duration: number;
    playing: boolean;
    speed: number;
    loop: boolean;
    fps: number | null;
    buffering: boolean;
  };
}
/** GuiVideoControlsMessage(uuid: 'str', container_uuid: 'str', props: 'GuiVideoControlsProps')
 *
 * (automatically generated)
 */
export interface GuiVideoControlsMessage {
  type: "GuiVideoControlsMessage";
  uuid: string;
  container_uuid: string;
  props: {
    order: number;
    label: string | null;
    sync_group: string;
    visible: boolean;
    _timeline: boolean;
  };
}
/** GuiDividerMessage(uuid: 'str', container_uuid: 'str', props: 'GuiDividerProps')
 *
 * (automatically generated)
 */
export interface GuiDividerMessage {
  type: "GuiDividerMessage";
  uuid: string;
  container_uuid: string;
  props: { order: number; visible: boolean };
}
/** GuiProgressBarMessage(uuid: 'str', container_uuid: 'str', props: 'GuiProgressBarProps')
 *
 * (automatically generated)
 */
export interface GuiProgressBarMessage {
  type: "GuiProgressBarMessage";
  uuid: string;
  container_uuid: string;
  props: { order: number; value: number; animated: boolean; visible: boolean };
}
/** GuiPlotlyMessage(uuid: 'str', container_uuid: 'str', props: 'GuiPlotlyProps')
 *
 * (automatically generated)
 */
export interface GuiPlotlyMessage {
  type: "GuiPlotlyMessage";
  uuid: string;
  container_uuid: string;
  props: {
    order: number;
    _plotly_json_str: string;
    _theme_templates: string;
    aspect: number;
    visible: boolean;
  };
}
/** GuiImageMessage(uuid: 'str', container_uuid: 'str', props: 'GuiImageProps')
 *
 * (automatically generated)
 */
export interface GuiImageMessage {
  type: "GuiImageMessage";
  uuid: string;
  container_uuid: string;
  props: {
    order: number;
    label: string | null;
    _data: Uint8Array<ArrayBuffer>;
    _format: "jpeg" | "png";
    visible: boolean;
  };
}
/** GuiTabGroupMessage(uuid: 'str', container_uuid: 'str', props: 'GuiTabGroupProps')
 *
 * (automatically generated)
 */
export interface GuiTabGroupMessage {
  type: "GuiTabGroupMessage";
  uuid: string;
  container_uuid: string;
  props: { order: number; visible: boolean };
}
/** GuiButtonMessage(uuid: 'str', value: 'bool', container_uuid: 'str', props: 'GuiButtonProps')
 *
 * (automatically generated)
 */
export interface GuiButtonMessage {
  type: "GuiButtonMessage";
  uuid: string;
  value: boolean;
  container_uuid: string;
  props: {
    order: number;
    label: string | null;
    hint: string | null;
    visible: boolean;
    disabled: boolean;
    text: string;
    color: "default" | "inverse";
    _icon_html: string | null;
    _hold_callback_freqs: number[];
    _prefetch: boolean;
    _busy: boolean;
  };
}
/** GuiUploadButtonMessage(uuid: 'str', container_uuid: 'str', props: 'GuiUploadButtonProps')
 *
 * (automatically generated)
 */
export interface GuiUploadButtonMessage {
  type: "GuiUploadButtonMessage";
  uuid: string;
  container_uuid: string;
  props: {
    order: number;
    label: string | null;
    hint: string | null;
    visible: boolean;
    disabled: boolean;
    text: string;
    color: "default" | "inverse";
    _icon_html: string | null;
    mime_type: string;
  };
}
/** GuiSliderMessage(uuid: 'str', value: 'float', container_uuid: 'str', props: 'GuiSliderProps')
 *
 * (automatically generated)
 */
export interface GuiSliderMessage {
  type: "GuiSliderMessage";
  uuid: string;
  value: number;
  container_uuid: string;
  props: {
    order: number;
    label: string | null;
    hint: string | null;
    visible: boolean;
    disabled: boolean;
    min: number;
    max: number;
    step: number;
    precision: number;
    show_value: boolean;
    marks: { value: number; label: string | null }[] | null;
  };
}
/** GuiMultiSliderMessage(uuid: 'str', value: 'Tuple[float, ...]', container_uuid: 'str', props: 'GuiMultiSliderProps')
 *
 * (automatically generated)
 */
export interface GuiMultiSliderMessage {
  type: "GuiMultiSliderMessage";
  uuid: string;
  value: number[];
  container_uuid: string;
  props: {
    order: number;
    label: string | null;
    hint: string | null;
    visible: boolean;
    disabled: boolean;
    min: number;
    max: number;
    step: number;
    min_range: number | null;
    precision: number;
    fixed_endpoints: boolean;
    marks: { value: number; label: string | null }[] | null;
  };
}
/** GuiNumberMessage(uuid: 'str', value: 'float', container_uuid: 'str', props: 'GuiNumberProps')
 *
 * (automatically generated)
 */
export interface GuiNumberMessage {
  type: "GuiNumberMessage";
  uuid: string;
  value: number;
  container_uuid: string;
  props: {
    order: number;
    label: string | null;
    hint: string | null;
    visible: boolean;
    disabled: boolean;
    precision: number;
    step: number;
    min: number | null;
    max: number | null;
  };
}
/** GuiToggleGroupMessage(uuid: 'str', value: 'Tuple[str, ...]', container_uuid: 'str', props: 'GuiToggleGroupProps')
 *
 * (automatically generated)
 */
export interface GuiToggleGroupMessage {
  type: "GuiToggleGroupMessage";
  uuid: string;
  value: string[];
  container_uuid: string;
  props: {
    order: number;
    label: string | null;
    hint: string | null;
    visible: boolean;
    disabled: boolean;
    color: ("default" | "inverse")[];
    options: string[];
    multiple: boolean;
    required: boolean;
    merge: boolean[];
  };
}
/** GuiColorMessage(uuid: 'str', value: 'Union[Tuple[int, int, int], Tuple[int, int, int, int]]', container_uuid: 'str', props: 'GuiColorProps')
 *
 * (automatically generated)
 */
export interface GuiColorMessage {
  type: "GuiColorMessage";
  uuid: string;
  value: [number, number, number] | [number, number, number, number];
  container_uuid: string;
  props: {
    order: number;
    label: string | null;
    hint: string | null;
    visible: boolean;
    disabled: boolean;
  };
}
/** GuiCheckboxMessage(uuid: 'str', value: 'bool', container_uuid: 'str', props: 'GuiCheckboxProps')
 *
 * (automatically generated)
 */
export interface GuiCheckboxMessage {
  type: "GuiCheckboxMessage";
  uuid: string;
  value: boolean;
  container_uuid: string;
  props: {
    order: number;
    label: string | null;
    hint: string | null;
    visible: boolean;
    disabled: boolean;
  };
}
/** GuiVectorMessage(uuid: 'str', value: 'Tuple[float, ...]', container_uuid: 'str', props: 'GuiVectorProps')
 *
 * (automatically generated)
 */
export interface GuiVectorMessage {
  type: "GuiVectorMessage";
  uuid: string;
  value: number[];
  container_uuid: string;
  props: {
    order: number;
    label: string | null;
    hint: string | null;
    visible: boolean;
    disabled: boolean;
    min: number[] | null;
    max: number[] | null;
    step: number;
    precision: number;
  };
}
/** GuiTextMessage(uuid: 'str', value: 'str', container_uuid: 'str', props: 'GuiTextProps')
 *
 * (automatically generated)
 */
export interface GuiTextMessage {
  type: "GuiTextMessage";
  uuid: string;
  value: string;
  container_uuid: string;
  props: {
    order: number;
    label: string | null;
    hint: string | null;
    visible: boolean;
    disabled: boolean;
    multiline: boolean;
    rows: number | null;
    editable: boolean;
    markdown: boolean;
    _source: string;
  };
}
/** GuiListMessage(uuid: 'str', value: 'Union[Tuple[str, ...], Tuple[Tuple[str, bool], ...]]', container_uuid: 'str', props: 'GuiListProps')
 *
 * (automatically generated)
 */
export interface GuiListMessage {
  type: "GuiListMessage";
  uuid: string;
  value: string[] | [string, boolean][];
  container_uuid: string;
  props: {
    order: number;
    label: string | null;
    hint: string | null;
    visible: boolean;
    disabled: boolean;
    mark: "check" | "radio" | null;
    frozen: boolean;
  };
}
/** GuiDropdownMessage(uuid: 'str', value: 'str', container_uuid: 'str', props: 'GuiDropdownProps')
 *
 * (automatically generated)
 */
export interface GuiDropdownMessage {
  type: "GuiDropdownMessage";
  uuid: string;
  value: string;
  container_uuid: string;
  props: {
    order: number;
    label: string | null;
    hint: string | null;
    visible: boolean;
    disabled: boolean;
    options: string[];
    searchable: boolean;
  };
}
/** GuiButtonGroupMessage(uuid: 'str', value: 'str', container_uuid: 'str', props: 'GuiButtonGroupProps')
 *
 * (automatically generated)
 */
export interface GuiButtonGroupMessage {
  type: "GuiButtonGroupMessage";
  uuid: string;
  value: string;
  container_uuid: string;
  props: {
    order: number;
    label: string | null;
    hint: string | null;
    visible: boolean;
    disabled: boolean;
    color: ("default" | "inverse")[];
    options: string[];
    merge: boolean[];
  };
}
/** Remove one GUI element or tab, and every descendant it lists, atomically.
 *
 * (automatically generated)
 */
export interface GuiRemoveMessage {
  type: "GuiRemoveMessage";
  uuid: string;
  removed_uuids: string[];
}
/** Run JavaScript on the client; used to load Plotly's runtime.
 *
 * (automatically generated)
 */
export interface RunJavascriptMessage {
  type: "RunJavascriptMessage";
  source: string;
}
/** Show a notification.
 *
 * (automatically generated)
 */
export interface NotificationShowMessage {
  type: "NotificationShowMessage";
  uuid: string;
  props: {
    title: string;
    body: string;
    loading: boolean;
    with_close_button: boolean;
    auto_close_seconds: number | null;
  };
}
/** Update a notification, with its full props.
 *
 * (automatically generated)
 */
export interface NotificationUpdateMessage {
  type: "NotificationUpdateMessage";
  uuid: string;
  props: {
    title: string;
    body: string;
    loading: boolean;
    with_close_button: boolean;
    auto_close_seconds: number | null;
  };
}
/** Remove a specific notification.
 *
 * (automatically generated)
 */
export interface RemoveNotificationMessage {
  type: "RemoveNotificationMessage";
  uuid: string;
}
/** Sent client->server when the user presses a form's Reset.
 *
 * (automatically generated)
 */
export interface GuiFormResetMessage {
  type: "GuiFormResetMessage";
  uuid: string;
}
/** A form submission, in both directions.
 *
 * A browser sends it on submit; the server runs ``on_submit`` and broadcasts
 * it, as it does after :meth:`GuiFormHandle.submit_form`, and browsers then
 * close the form's popout.
 *
 * (automatically generated)
 */
export interface GuiFormSubmitMessage {
  type: "GuiFormSubmitMessage";
  uuid: string;
}
/** GuiPlaybackCommandMessage(uuid: 'str', action: 'PlaybackAction', value: 'float')
 *
 * (automatically generated)
 */
export interface GuiPlaybackCommandMessage {
  type: "GuiPlaybackCommandMessage";
  uuid: string;
  action: "play" | "pause" | "seek" | "step" | "speed" | "loop";
  value: number;
}
/** Sent client -> server: one browser's timeline for a video group.
 *
 * (automatically generated)
 */
export interface GuiVideoTimelineMessage {
  type: "GuiVideoTimelineMessage";
  uuid: string;
  time: number;
  duration: number;
  playing: boolean;
  rate: number;
  loop: boolean;
  changed: boolean;
}
/** Declare one tab of a group, before any of its children.
 *
 * Tabs have a lifecycle of their own, so every replay prefix is valid and
 * tabs keep their order.
 *
 * (automatically generated)
 */
export interface GuiTabMessage {
  type: "GuiTabMessage";
  uuid: string;
  group_uuid: string;
  props: { label: string; _icon_html: string | null };
}
/** Update a declared tab's props.
 *
 * (automatically generated)
 */
export interface GuiTabUpdateMessage {
  type: "GuiTabUpdateMessage";
  uuid: string;
  group_uuid: string;
  props: { label: string; _icon_html: string | null };
}
/** GuiModalMessage(order: 'float', uuid: 'str', title: 'str')
 *
 * (automatically generated)
 */
export interface GuiModalMessage {
  type: "GuiModalMessage";
  order: number;
  uuid: string;
  title: string;
}
/** GuiCloseModalMessage(uuid: 'str', removed_uuids: 'Tuple[str, ...]' = ())
 *
 * (automatically generated)
 */
export interface GuiCloseModalMessage {
  type: "GuiCloseModalMessage";
  uuid: string;
  removed_uuids: string[];
}
/** Sent client -> server at a hold callback's frequency while a button is held.
 *
 * (automatically generated)
 */
export interface GuiButtonHoldMessage {
  type: "GuiButtonHoldMessage";
  uuid: string;
  frequency: number;
}
/** A preview-button press with the digest of its retained document, if any.
 *
 * (automatically generated)
 */
export interface GuiPreviewOpenMessage {
  type: "GuiPreviewOpenMessage";
  uuid: string;
  request_uuid: string;
  cached_key: string | null;
}
/** The prepared document's identity, or confirmation of retained contents.
 *
 * (automatically generated)
 */
export interface GuiPreviewReadyMessage {
  type: "GuiPreviewReadyMessage";
  uuid: string;
  request_uuid: string | null;
  cache_key: string | null;
  source_version: string | null;
  reused: boolean;
}
/** Sent client -> server when a preview button scrolls into view.
 *
 * The server starts the transfer a press would, with disposition ``warm``, so
 * the file is already in the browser if the press comes.
 *
 * (automatically generated)
 */
export interface GuiPreviewWarmMessage {
  type: "GuiPreviewWarmMessage";
  uuid: string;
}
/** Server->client: ordered text chunks, independent of image preparation.
 *
 * Also sent while warming. A stream has one source revision and grows until
 * ``done``; clients keep existing document blocks while appending new ones.
 *
 *
 * (automatically generated)
 */
export interface GuiPreviewTextMessage {
  type: "GuiPreviewTextMessage";
  uuid: string;
  filename: string;
  mime_type: string;
  size_bytes: number;
  text: string;
  stream_uuid: string;
  source_version: string | null;
  part_index: number;
  done: boolean;
}
/** Server->client: one validated image for an existing text stream.
 *
 * Published in document order, before later images finish preparing.
 * The final file transfer still owns complete, downloadable contents.
 *
 *
 * (automatically generated)
 */
export interface GuiPreviewImageMessage {
  type: "GuiPreviewImageMessage";
  uuid: string;
  stream_uuid: string;
  source: string;
  url: string;
}
/** Server->client: a preview button could not produce its requested file.
 *
 * Closes only a still-pending local popup for this source. The accompanying
 * notification explains the failure; completed previews remain in place.
 *
 *
 * (automatically generated)
 */
export interface GuiPreviewCancelMessage {
  type: "GuiPreviewCancelMessage";
  uuid: string;
}
/** Sent client -> server when a preview's reload is pressed.
 *
 * Resolved like a press of the button, running its content function if it
 * has one, and sent back with disposition ``reload``.
 *
 * (automatically generated)
 */
export interface GuiPreviewReloadMessage {
  type: "GuiPreviewReloadMessage";
  uuid: string;
}
/** Sent client -> server each second while a preview is open.
 *
 * The server resends the file only when the file on disk no longer matches
 * ``version``. Watching is not a press, so it never runs a content function.
 *
 * (automatically generated)
 */
export interface GuiPreviewWatchMessage {
  type: "GuiPreviewWatchMessage";
  uuid: string;
  version: string | null;
}
/** Sent client <-> server when properties of a GUI component change.
 *
 * (automatically generated)
 */
export interface GuiUpdateMessage {
  type: "GuiUpdateMessage";
  uuid: string;
  updates: { [key: string]: any };
}
/** Sent client -> server when a dropdown menu opens.
 *
 * (automatically generated)
 */
export interface GuiDropdownOpenMessage {
  type: "GuiDropdownOpenMessage";
  uuid: string;
}
/** A GUI input edit whose dependent panes the browser has already hidden.
 *
 * (automatically generated)
 */
export interface GuiRefreshMessage {
  type: "GuiRefreshMessage";
  uuid: string;
  updates: { [key: string]: any };
  request_id: string;
}
/** A pane's placement, retained in creation order. Content messages have
 * their own lifecycle, so replacing content never reorders placement.
 *
 * (automatically generated)
 */
export interface ViewportPaneMessage {
  type: "ViewportPaneMessage";
  page_id: string;
  pane_id: string;
  placement: "left" | "right" | "top" | "bottom";
  relative_to: string | null;
  equalize_group: string[];
  props: { title: string; visible: boolean; loading: boolean | string };
}
/** An empty pane's content, which also clears a pane.
 *
 * (automatically generated)
 */
export interface ViewportEmptyMessage {
  type: "ViewportEmptyMessage";
  page_id: string;
  pane_id: string;
  placement: "left" | "right" | "top" | "bottom";
  relative_to: string | null;
  equalize_group: string[];
  props: { title: string; visible: boolean; loading: boolean | string };
}
/** An image pane's content.
 *
 * (automatically generated)
 */
export interface ViewportImageMessage {
  type: "ViewportImageMessage";
  page_id: string;
  pane_id: string;
  placement: "left" | "right" | "top" | "bottom";
  relative_to: string | null;
  equalize_group: string[];
  props: {
    _data: Uint8Array<ArrayBuffer>;
    _format: "jpeg" | "png";
    title: string;
    visible: boolean;
    loading: boolean | string;
    fit: "fit" | "fill" | "stretch" | null;
  };
}
/** A Matplotlib pane's content.
 *
 * (automatically generated)
 */
export interface ViewportMatplotlibMessage {
  type: "ViewportMatplotlibMessage";
  page_id: string;
  pane_id: string;
  placement: "left" | "right" | "top" | "bottom";
  relative_to: string | null;
  equalize_group: string[];
  props: {
    _svg: string;
    title: string;
    visible: boolean;
    loading: boolean | string;
  };
}
/** A Plotly pane's content.
 *
 * (automatically generated)
 */
export interface ViewportPlotlyMessage {
  type: "ViewportPlotlyMessage";
  page_id: string;
  pane_id: string;
  placement: "left" | "right" | "top" | "bottom";
  relative_to: string | null;
  equalize_group: string[];
  props: {
    _plotly_json_str: string;
    _theme_templates: string;
    title: string;
    visible: boolean;
    loading: boolean | string;
  };
}
/** A video pane's content.
 *
 * (automatically generated)
 */
export interface ViewportVideoMessage {
  type: "ViewportVideoMessage";
  page_id: string;
  pane_id: string;
  placement: "left" | "right" | "top" | "bottom";
  relative_to: string | null;
  equalize_group: string[];
  props: {
    _url: string;
    autoplay: boolean;
    loop: boolean;
    muted: boolean;
    controls: boolean;
    sync_group: string | null;
    fps: number | null;
    title: string;
    visible: boolean;
    loading: boolean | string;
  };
}
/** A Viser pane's content.
 *
 * (automatically generated)
 */
export interface ViewportViserMessage {
  type: "ViewportViserMessage";
  page_id: string;
  pane_id: string;
  placement: "left" | "right" | "top" | "bottom";
  relative_to: string | null;
  equalize_group: string[];
  props: {
    _url: string;
    title: string;
    visible: boolean;
    loading: boolean | string;
  };
}
/** Update properties of a pane.
 *
 * (automatically generated)
 */
export interface ViewportPaneUpdateMessage {
  type: "ViewportPaneUpdateMessage";
  page_id: string;
  pane_id: string;
  updates: { [key: string]: any };
}
/** Remove a pane.
 *
 * (automatically generated)
 */
export interface ViewportPaneRemoveMessage {
  type: "ViewportPaneRemoveMessage";
  page_id: string;
  pane_id: string;
}
/** A page's authoritative pane IDs, which browsers reconcile saved layouts with.
 *
 * (automatically generated)
 */
export interface ViewportPaneSnapshotMessage {
  type: "ViewportPaneSnapshotMessage";
  page_id: string;
  pane_ids: string[];
}
/** Identify the workspace for browser layout persistence.
 *
 * (automatically generated)
 */
export interface WorkspaceConfigurationMessage {
  type: "WorkspaceConfigurationMessage";
  workspace_id: string;
}
/** Declare one page before publishing any panes that belong to it.
 *
 * (automatically generated)
 */
export interface PageCreateMessage {
  type: "PageCreateMessage";
  page_id: string;
  name: string;
  is_default: boolean;
}
/** Authoritative page IDs after the declarations in this stream.
 *
 * (automatically generated)
 */
export interface PageCatalogMessage {
  type: "PageCatalogMessage";
  page_ids: string[];
}
/** Select the one page whose retained payload this browser receives.
 *
 * (automatically generated)
 */
export interface PageSubscribeMessage {
  type: "PageSubscribeMessage";
  page_id: string;
  generation: number;
}
/** Open a generation before its retained page replay.
 *
 * (automatically generated)
 */
export interface PageStreamBeginMessage {
  type: "PageStreamBeginMessage";
  page_id: string;
  generation: number;
}
/** Mark one page generation complete enough to render.
 *
 * (automatically generated)
 */
export interface PageStreamReadyMessage {
  type: "PageStreamReadyMessage";
  page_id: string;
  generation: number;
}
/** Update a page's display name without changing its stable identity.
 *
 * (automatically generated)
 */
export interface PageUpdateMessage {
  type: "PageUpdateMessage";
  page_id: string;
  name: string;
}
/** Configure where the control panel starts and the initial theme.
 *
 * (automatically generated)
 */
export interface ThemeConfigurationMessage {
  type: "ThemeConfigurationMessage";
  control_layout: "floating" | "left" | "right";
  theme: "auto" | "light" | "dark";
}
/** Start an upload from a client.
 *
 * (automatically generated)
 */
export interface FileTransferStartUpload {
  type: "FileTransferStartUpload";
  source_component_uuid: string;
  transfer_uuid: string;
  filename: string;
  mime_type: string;
  part_count: number;
  size_bytes: number;
}
/** Start a file transfer to a client.
 *
 * (automatically generated)
 */
export interface FileTransferStartDownload {
  type: "FileTransferStartDownload";
  disposition: "save" | "link" | "preview" | "warm" | "reload";
  transfer_uuid: string;
  filename: string;
  mime_type: string;
  part_count: number;
  size_bytes: number;
  source_uuid: string | null;
  source_version: string | null;
}
/** One part of a file transfer, in either direction.
 *
 * (automatically generated)
 */
export interface FileTransferPart {
  type: "FileTransferPart";
  source_component_uuid: string | null;
  transfer_uuid: string;
  part_index: number;
  content: Uint8Array<ArrayBuffer>;
}
/** Cancel a file transfer in either direction with a short reason.
 *
 * (automatically generated)
 */
export interface FileTransferAbort {
  type: "FileTransferAbort";
  transfer_uuid: string;
  reason: string;
}
/** Acknowledge the bytes of an upload the server has received.
 *
 * (automatically generated)
 */
export interface FileTransferPartAck {
  type: "FileTransferPartAck";
  source_component_uuid: string | null;
  transfer_uuid: string;
  transferred_bytes: number;
  total_bytes: number;
}
/** Sent client -> server to time a round trip; answered at once.
 *
 * (automatically generated)
 */
export interface ClientPingMessage {
  type: "ClientPingMessage";
  sent_ms: number;
}
/** The answer to one ping.
 *
 * (automatically generated)
 */
export interface ServerPongMessage {
  type: "ServerPongMessage";
  sent_ms: number;
}
/** Add a command to the command palette.
 *
 * (automatically generated)
 */
export interface RegisterCommandMessage {
  type: "RegisterCommandMessage";
  uuid: string;
  container_uuid: string;
  props: {
    label: string;
    description: string | null;
    hotkey:
      | "A"
      | "B"
      | "C"
      | "D"
      | "E"
      | "F"
      | "G"
      | "H"
      | "I"
      | "J"
      | "K"
      | "L"
      | "M"
      | "N"
      | "O"
      | "P"
      | "Q"
      | "R"
      | "S"
      | "T"
      | "U"
      | "V"
      | "W"
      | "X"
      | "Y"
      | "Z"
      | "0"
      | "1"
      | "2"
      | "3"
      | "4"
      | "5"
      | "6"
      | "7"
      | "8"
      | "9"
      | "space"
      | "enter"
      | "escape"
      | "tab"
      | "backspace"
      | "delete"
      | "insert"
      | "home"
      | "end"
      | "pageup"
      | "pagedown"
      | "arrowup"
      | "arrowdown"
      | "arrowleft"
      | "arrowright"
      | null;
    modifier:
      | "cmd/ctrl"
      | "alt"
      | "shift"
      | "cmd/ctrl+alt"
      | "cmd/ctrl+shift"
      | "alt+shift"
      | "cmd/ctrl+alt+shift"
      | null;
    _icon_html: string | null;
    disabled: boolean;
  };
}
/** Update a command's props.
 *
 * (automatically generated)
 */
export interface CommandUpdateMessage {
  type: "CommandUpdateMessage";
  uuid: string;
  updates: { [key: string]: any };
}
/** Remove a command from the command palette.
 *
 * (automatically generated)
 */
export interface RemoveCommandMessage {
  type: "RemoveCommandMessage";
  uuid: string;
}
/** Sent client -> server when a command is triggered.
 *
 * (automatically generated)
 */
export interface CommandTriggerMessage {
  type: "CommandTriggerMessage";
  uuid: string;
}

export type Message =
  | GuiFolderMessage
  | GuiFormMessage
  | GuiHtmlMessage
  | GuiPlaybackMessage
  | GuiVideoControlsMessage
  | GuiDividerMessage
  | GuiProgressBarMessage
  | GuiPlotlyMessage
  | GuiImageMessage
  | GuiTabGroupMessage
  | GuiButtonMessage
  | GuiUploadButtonMessage
  | GuiSliderMessage
  | GuiMultiSliderMessage
  | GuiNumberMessage
  | GuiToggleGroupMessage
  | GuiColorMessage
  | GuiCheckboxMessage
  | GuiVectorMessage
  | GuiTextMessage
  | GuiListMessage
  | GuiDropdownMessage
  | GuiButtonGroupMessage
  | GuiRemoveMessage
  | RunJavascriptMessage
  | NotificationShowMessage
  | NotificationUpdateMessage
  | RemoveNotificationMessage
  | GuiFormResetMessage
  | GuiFormSubmitMessage
  | GuiPlaybackCommandMessage
  | GuiVideoTimelineMessage
  | GuiTabMessage
  | GuiTabUpdateMessage
  | GuiModalMessage
  | GuiCloseModalMessage
  | GuiButtonHoldMessage
  | GuiPreviewOpenMessage
  | GuiPreviewReadyMessage
  | GuiPreviewWarmMessage
  | GuiPreviewTextMessage
  | GuiPreviewImageMessage
  | GuiPreviewCancelMessage
  | GuiPreviewReloadMessage
  | GuiPreviewWatchMessage
  | GuiUpdateMessage
  | GuiDropdownOpenMessage
  | GuiRefreshMessage
  | ViewportPaneMessage
  | ViewportEmptyMessage
  | ViewportImageMessage
  | ViewportMatplotlibMessage
  | ViewportPlotlyMessage
  | ViewportVideoMessage
  | ViewportViserMessage
  | ViewportPaneUpdateMessage
  | ViewportPaneRemoveMessage
  | ViewportPaneSnapshotMessage
  | WorkspaceConfigurationMessage
  | PageCreateMessage
  | PageCatalogMessage
  | PageSubscribeMessage
  | PageStreamBeginMessage
  | PageStreamReadyMessage
  | PageUpdateMessage
  | ThemeConfigurationMessage
  | FileTransferStartUpload
  | FileTransferStartDownload
  | FileTransferPart
  | FileTransferAbort
  | FileTransferPartAck
  | ClientPingMessage
  | ServerPongMessage
  | RegisterCommandMessage
  | CommandUpdateMessage
  | RemoveCommandMessage
  | CommandTriggerMessage;
export type GuiComponentMessage =
  | GuiFolderMessage
  | GuiFormMessage
  | GuiHtmlMessage
  | GuiPlaybackMessage
  | GuiVideoControlsMessage
  | GuiDividerMessage
  | GuiProgressBarMessage
  | GuiPlotlyMessage
  | GuiImageMessage
  | GuiTabGroupMessage
  | GuiButtonMessage
  | GuiUploadButtonMessage
  | GuiSliderMessage
  | GuiMultiSliderMessage
  | GuiNumberMessage
  | GuiToggleGroupMessage
  | GuiColorMessage
  | GuiCheckboxMessage
  | GuiVectorMessage
  | GuiTextMessage
  | GuiListMessage
  | GuiDropdownMessage
  | GuiButtonGroupMessage;
const typeSetGuiComponentMessage = new Set([
  "GuiFolderMessage",
  "GuiFormMessage",
  "GuiHtmlMessage",
  "GuiPlaybackMessage",
  "GuiVideoControlsMessage",
  "GuiDividerMessage",
  "GuiProgressBarMessage",
  "GuiPlotlyMessage",
  "GuiImageMessage",
  "GuiTabGroupMessage",
  "GuiButtonMessage",
  "GuiUploadButtonMessage",
  "GuiSliderMessage",
  "GuiMultiSliderMessage",
  "GuiNumberMessage",
  "GuiToggleGroupMessage",
  "GuiColorMessage",
  "GuiCheckboxMessage",
  "GuiVectorMessage",
  "GuiTextMessage",
  "GuiListMessage",
  "GuiDropdownMessage",
  "GuiButtonGroupMessage",
]);
export function isGuiComponentMessage(
  message: Message,
): message is GuiComponentMessage {
  return typeSetGuiComponentMessage.has(message.type);
}

/** Hash of the package version and message schema this bundle was built
 * against. Sent at connect, so a server running different code is turned
 * away with a reason instead of feeding the page fields it cannot read. */
export const LEIKA_PROTOCOL = "73e55550eb3d";
