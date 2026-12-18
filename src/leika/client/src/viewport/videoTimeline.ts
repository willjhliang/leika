import type { Store } from "../store";
import type { GuiState } from "../ControlPanel/GuiState";
import type { ViewportState } from "./ViewportState";
import type { GuiPlaybackTimelineMessage } from "../WebsocketMessages";
import {
  frameAt,
  groupPlaybackKey,
  type VideoPlayback,
  type VideoPlaybackRegistry,
} from "./videoPlayback";

export type VideoTimeline = Omit<GuiPlaybackTimelineMessage, "type" | "uuid">;

/** Report one group's timeline as this browser presents it: each frame its
 * leading video presents (at most `fps` a second, except the frame after a
 * seek), and, marked `changed`, each play, pause, rate, loop or duration change,
 * a new leader, the page becoming visible, and the frame after a timeline seek.
 * A hidden page, or one showing none of the group's videos, reports nothing. */
export function reportVideoTimeline(
  playback: Pick<VideoPlayback, "state">,
  send: (timeline: VideoTimeline) => void,
): () => void {
  let video: HTMLVideoElement | null = null;
  let request = 0;
  /** Media time of the last frame the leading video presented. */
  let presented: number | null = null;
  let seeked = true;
  /** A timeline seek's frame has yet to be reported. */
  let timelineSeek = false;
  /** Frames presented before this `performance.now()` are not reported. */
  let due = -Infinity;
  let last = playback.state.get();

  const report = (changed: boolean) => {
    if (video === null || document.hidden) return;
    const { duration, paused, rate, loop, fps } = playback.state.get();
    // Paused media shows the frame at its position, where browsers disagree
    // on the presented frame's media time (WebKit's can run frames ahead).
    // The time reported is that frame's own start: Firefox reports a frame's
    // media time as the position it was presented for, which a paused seek
    // puts inside the frame.
    const position =
      paused || presented === null ? video.currentTime : presented;
    const time = fps ? frameAt(position, fps) / fps : position;
    send({ time, duration, playing: !paused, speed: rate, loop, changed });
  };
  const onFrame = (now: number, frame: VideoFrameCallbackMetadata) => {
    request = video!.requestVideoFrameCallback(onFrame);
    presented = frame.mediaTime;
    if (!seeked && !timelineSeek && now < due) return;
    const { fps } = playback.state.get();
    const interval = fps ? 1000 / fps : 0;
    // A quarter-frame of slack absorbs callback jitter; the steady rate
    // still stays at or below fps.
    due = Math.max(due + interval, now + 0.75 * interval);
    seeked = false;
    report(timelineSeek);
    timelineSeek = false;
  };
  const onSeeking = () => {
    seeked = true;
  };
  const onVisibility = () => report(true);
  const detach = () => {
    video?.cancelVideoFrameCallback(request);
    video?.removeEventListener("seeking", onSeeking);
  };
  const follow = (leader: HTMLVideoElement | null) => {
    detach();
    video = leader;
    presented = null;
    seeked = true;
    video?.addEventListener("seeking", onSeeking);
    request = video?.requestVideoFrameCallback(onFrame) ?? 0;
    report(true);
  };
  const onState = () => {
    const state = playback.state.get();
    const changed = (["paused", "rate", "loop", "duration"] as const).some(
      (key) => state[key] !== last[key],
    );
    timelineSeek ||= state.seeks !== last.seeks;
    last = state;
    if (state.leader !== video) follow(state.leader);
    else if (changed) report(true);
  };
  const unsubscribe = playback.state.subscribe(onState);
  document.addEventListener("visibilitychange", onVisibility);
  follow(last.leader);
  return () => {
    unsubscribe();
    document.removeEventListener("visibilitychange", onVisibility);
    detach();
  };
}

/** Report every group whose timeline Python asked for, as GUI state lists
 * them, on the active page, until the returned function stops them all. */
export function reportVideoTimelines(
  gui: Store<GuiState>,
  viewport: Store<ViewportState>,
  registry: VideoPlaybackRegistry,
  send: (message: GuiPlaybackTimelineMessage) => void,
): () => void {
  const reporters = new Map<string, { key: string; stop: () => void }>();
  /** Report the groups `pageId` shows; null stops every report. */
  const sync = (pageId = viewport.get().activePageId) => {
    const wanted = new Map(
      pageId === null
        ? []
        : Object.entries(gui.get().videoTimelines).map(([uuid, group]) => [
            uuid,
            groupPlaybackKey(pageId, group),
          ]),
    );
    for (const [uuid, { key, stop }] of reporters) {
      if (wanted.get(uuid) === key) continue;
      stop();
      reporters.delete(uuid);
    }
    for (const [uuid, key] of wanted) {
      if (reporters.has(uuid)) continue;
      const release = registry.retain(key);
      const stop = reportVideoTimeline(registry.get(key), (timeline) =>
        send({ type: "GuiPlaybackTimelineMessage", uuid, ...timeline }),
      );
      reporters.set(uuid, {
        key,
        stop: () => {
          stop();
          release();
        },
      });
    }
  };
  sync();
  const stops = [gui.subscribe(() => sync()), viewport.subscribe(() => sync())];
  return () => {
    stops.forEach((stop) => stop());
    sync(null);
  };
}
