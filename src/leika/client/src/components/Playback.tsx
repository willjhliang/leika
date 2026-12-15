import * as React from "react";

import { useGuiComponent } from "../ControlPanel/GuiComponentContext";
import { useViewer } from "../ViewerContext";
import type {
  GuiPlaybackCommandMessage,
  GuiPlaybackMessage,
  GuiVideoControlsMessage,
} from "../WebsocketMessages";
import {
  type PlaybackController,
  type PlaybackState,
  PlaybackControls,
} from "../viewport/PlaybackControls";
import { groupPlaybackKey } from "../viewport/videoPlayback";
import { GuiInputRow } from "./common";

/** Python publishes the time; the browser sends only what the viewer asks. */
export function PlaybackComponent({ uuid, props }: GuiPlaybackMessage) {
  const { messageSender } = useGuiComponent();
  const send = (action: GuiPlaybackCommandMessage["action"], value = 0) =>
    messageSender(
      { type: "GuiPlaybackCommandMessage", uuid, action, value },
      { coalesce: false },
    );
  const state: PlaybackState = {
    time: props.time,
    duration: props.duration,
    paused: !props.playing,
    rate: props.speed,
    loop: props.loop,
    fps: props.fps,
    buffering: props.buffering,
    error: false,
  };
  const playback: PlaybackController = {
    // Python's updates re-render this row, so a slice is read, not subscribed.
    state: (select) => select(state),
    play: () => send("play"),
    pause: () => send("pause"),
    seek: (time: number) => send("seek", time),
    step: (direction: number) => send("step", direction),
    setRate: (speed: number) => send("speed", speed),
    toggleLoop: () => send("loop"),
  };
  return (
    <GuiInputRow
      uuid={uuid}
      label={props.label}
      associateLabel={false}
      disabled={props.disabled}
    >
      <PlaybackControls
        playback={playback}
        label={props.label}
        disabled={props.disabled}
      />
    </GuiInputRow>
  );
}

/** Controls for the videos of one sync group on the active page, kept alive
 * while mounted. */
export function VideoControlsComponent({
  uuid,
  props,
}: GuiVideoControlsMessage) {
  const viewer = useViewer();
  const pageId = viewer.useViewport((state) => state.activePageId ?? "");
  const key = groupPlaybackKey(pageId, props.sync_group);
  React.useEffect(() => viewer.videoPlayback.retain(key), [viewer, key]);
  return (
    <GuiInputRow uuid={uuid} label={props.label} associateLabel={false}>
      <PlaybackControls
        playback={viewer.videoPlayback.get(key)}
        label={props.label}
      />
    </GuiInputRow>
  );
}
