import type { Store } from "../store";
import type { GuiState } from "../ControlPanel/GuiState";
import type { GuiVideoTimelineMessage } from "../WebsocketMessages";
import {
  groupPlaybackKey,
  type VideoPlayback,
  type VideoPlaybackRegistry,
} from "./videoPlayback";

export type VideoTimeline = Omit<GuiVideoTimelineMessage, "type" | "uuid">;

/** Report one group's timeline as this browser presents it: each frame its
 * leading video presents (at most `fps` a second, except the frame after a
 * seek), each play, pause, rate, loop or duration change, and once on start
 * and whenever the page becomes visible. A hidden page, or one showing none of
 * the group's videos, reports nothing. Every report but a plain presented
 * frame is `changed`, as is the frame presented after a timeline seek. */
export function reportVideoTimeline(
  playback: VideoPlayback,
  send: (timeline: VideoTimeline) => void,
): () => void {
  let video: HTMLVideoElement | null = null;
  let request = 0;
  /** Media time of the last frame the leading video presented. */
  let presented: number | null = null;
  let seeked = true;
  /** A timeline seek's frame has yet to be reported. */
  let pendingChange = false;
  /** Frames presented before this `performance.now()` are not reported. */
  let due = -Infinity;
  let last = playback.state.get();

  const report = (changed: boolean) => {
    if (video === null || document.hidden) return;
    const { duration, paused, rate, loop } = playback.state.get();
    const time = presented ?? video.currentTime;
    send({ time, duration, playing: !paused, rate, loop, changed });
  };
  const onVisibility = () => report(true);
  const onFrame = (now: number, frame: VideoFrameCallbackMetadata) => {
    request = video!.requestVideoFrameCallback(onFrame);
    presented = frame.mediaTime;
    const { fps } = playback.state.get();
    const interval = fps === null ? 0 : 1000 / fps;
    if (!seeked && !pendingChange && now < due) return;
    // A quarter-frame of slack absorbs callback jitter; the steady rate
    // still stays at or below fps.
    due = Math.max(due + interval, now + 0.75 * interval);
    seeked = false;
    report(pendingChange);
    pendingChange = false;
  };
  const onSeeking = () => {
    seeked = true;
  };
  const follow = () => {
    const next = playback.leader.get().video;
    if (next === video) return;
    video?.cancelVideoFrameCallback(request);
    video?.removeEventListener("seeking", onSeeking);
    video = next;
    presented = null;
    seeked = true;
    if (video === null) return;
    video.addEventListener("seeking", onSeeking);
    request = video.requestVideoFrameCallback(onFrame);
    report(true);
  };
  const onState = () => {
    const state = playback.state.get();
    const changed =
      state.paused !== last.paused ||
      state.rate !== last.rate ||
      state.loop !== last.loop ||
      state.duration !== last.duration;
    last = state;
    if (changed) report(true);
  };
  const onSeek = () => {
    pendingChange = true;
  };
  const unsubscribeLeader = playback.leader.subscribe(follow);
  const unsubscribeState = playback.state.subscribe(onState);
  const unsubscribeSeeks = playback.seeks.subscribe(onSeek);
  document.addEventListener("visibilitychange", onVisibility);
  follow();
  return () => {
    unsubscribeLeader();
    unsubscribeState();
    unsubscribeSeeks();
    document.removeEventListener("visibilitychange", onVisibility);
    video?.cancelVideoFrameCallback(request);
    video?.removeEventListener("seeking", onSeeking);
  };
}

/** Report every group whose timeline Python asked for, as GUI state lists
 * them, until the returned function stops them all. */
export function reportVideoTimelines(
  gui: Store<GuiState>,
  registry: VideoPlaybackRegistry,
  send: (message: GuiVideoTimelineMessage) => void,
): () => void {
  const reporters = new Map<string, { group: string; stop: () => void }>();
  const sync = () => {
    const wanted = gui.get().videoTimelines;
    for (const [uuid, reporter] of reporters) {
      if (wanted[uuid] === reporter.group) continue;
      reporter.stop();
      reporters.delete(uuid);
    }
    for (const [uuid, group] of Object.entries(wanted)) {
      if (reporters.has(uuid)) continue;
      const key = groupPlaybackKey(group);
      const release = registry.retain(key);
      const stop = reportVideoTimeline(registry.get(key), (timeline) =>
        send({ type: "GuiVideoTimelineMessage", uuid, ...timeline }),
      );
      reporters.set(uuid, {
        group,
        stop: () => {
          stop();
          release();
        },
      });
    }
  };
  sync();
  const unsubscribe = gui.subscribe(sync);
  return () => {
    unsubscribe();
    reporters.forEach((reporter) => reporter.stop());
    reporters.clear();
  };
}
