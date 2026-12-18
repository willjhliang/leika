import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { VideoPlayback } from "./videoPlayback";
import { reportVideoTimeline, type VideoTimeline } from "./videoTimeline";

// A decoder that presents frames only when the test says so; the browser suite
// covers real requestVideoFrameCallback timing.
class Video extends EventTarget {
  currentTime = 0;
  private callback: VideoFrameRequestCallback | null = null;
  requestVideoFrameCallback(callback: VideoFrameRequestCallback) {
    this.callback = callback;
    return 1;
  }
  cancelVideoFrameCallback() {
    this.callback = null;
  }
  present(now: number, mediaTime: number, position = mediaTime) {
    const callback = this.callback;
    this.callback = null;
    this.currentTime = position;
    callback?.(now, { mediaTime } as VideoFrameCallbackMetadata);
  }
}

let page: EventTarget & { hidden: boolean };
let playback: VideoPlayback;
let sent: VideoTimeline[];
let stop: () => void;
beforeEach(() => {
  page = Object.assign(new EventTarget(), { hidden: false });
  vi.stubGlobal("document", page);
  playback = new VideoPlayback();
  playback.state.set({ duration: 2, paused: false, fps: 30 });
  sent = [];
  stop = reportVideoTimeline(playback, (timeline) => sent.push(timeline));
});
afterEach(() => {
  stop();
  vi.unstubAllGlobals();
});

function lead(): Video {
  const video = new Video();
  playback.state.set({ leader: video as unknown as HTMLVideoElement });
  return video;
}
function setHidden(hidden: boolean) {
  page.hidden = hidden;
  page.dispatchEvent(new Event("visibilitychange"));
}

it("reports once a video leads, then every presented frame up to fps", () => {
  expect(sent).toEqual([]);
  const video = lead();
  expect(sent).toEqual([
    {
      time: 0,
      duration: 2,
      playing: true,
      speed: 1,
      loop: true,
      changed: true,
    },
  ]);
  sent.length = 0;
  // A 60 Hz display at rate 2 presents every other 30 fps frame per refresh.
  for (let frame = 0; frame < 60; frame++)
    video.present(1000 + (frame * 1000) / 60, frame / 30);
  expect(sent.length).toBeGreaterThanOrEqual(29);
  expect(sent.length).toBeLessThanOrEqual(31);
  expect(sent.at(-1)!.time).toBeCloseTo(58 / 30);
});

it("keeps jittered frames at fps and reports the frame after a seek at once", () => {
  const video = lead();
  sent.length = 0;
  for (let frame = 0; frame < 30; frame++)
    video.present((frame * 1000) / 30 + (frame % 2 ? -2 : 2), frame / 30);
  expect(sent).toHaveLength(30);
  sent.length = 0;
  video.present(975, 1);
  expect(sent).toHaveLength(0);
  video.dispatchEvent(new Event("seeking"));
  video.present(980, 0.5);
  expect(sent.map((timeline) => timeline.time)).toEqual([0.5]);
});

it("reports state changes with the last presented time, and nothing while hidden", () => {
  const video = lead();
  video.present(0, 0.4);
  video.present(5, 13 / 30);
  sent.length = 0;
  playback.state.set({ paused: true, time: 0.45 });
  playback.state.set({ time: 0.46 });
  playback.state.set({ rate: 2 });
  playback.state.set({ loop: false });
  playback.state.set({ duration: 3 });
  const state = { time: 13 / 30, playing: false, changed: true };
  expect(sent).toEqual([
    { ...state, duration: 2, speed: 1, loop: true },
    { ...state, duration: 2, speed: 2, loop: true },
    { ...state, duration: 2, speed: 2, loop: false },
    { ...state, duration: 3, speed: 2, loop: false },
  ]);
  sent.length = 0;
  setHidden(true);
  playback.state.set({ paused: false });
  video.dispatchEvent(new Event("seeking"));
  video.present(100, 1);
  expect(sent).toEqual([]);
  setHidden(false);
  expect(sent).toEqual([
    {
      time: 1,
      duration: 3,
      playing: true,
      speed: 2,
      loop: false,
      changed: true,
    },
  ]);
});

it("reports the presented frame's start, from inside it or to the microsecond", () => {
  const video = lead();
  sent.length = 0;
  // Firefox: the position a paused seek presented the frame for.
  video.dispatchEvent(new Event("seeking"));
  video.present(0, 12.5 / 30);
  // Chromium: the frame's own start, to the microsecond.
  video.dispatchEvent(new Event("seeking"));
  video.present(10, 0.333333);
  expect(sent.map(({ time }) => time)).toEqual([12 / 30, 10 / 30]);
});

it("reports a paused video's frame by its position, not the time presented", () => {
  const video = lead();
  playback.state.set({ paused: true });
  sent.length = 0;
  // WebKit: a paused seek's frame presented two frames past its position.
  video.dispatchEvent(new Event("seeking"));
  video.present(0, 8.5 / 30, 6.5 / 30);
  expect(sent.map(({ time }) => time)).toEqual([6 / 30]);
});

it("follows a new leader and stops when stopped", () => {
  const first = lead();
  const second = lead();
  sent.length = 0;
  first.present(0, 1);
  second.present(0, 0.2);
  expect(sent.map((timeline) => timeline.time)).toEqual([0.2]);
  playback.state.set({ leader: null });
  second.present(50, 0.3);
  stop();
  playback.state.set({ paused: true });
  expect(sent).toHaveLength(1);
});

it("marks only a timeline seek's frame as changed, not plain or corrective frames", () => {
  const video = lead();
  sent.length = 0;
  video.present(0, 0);
  video.present(40, 1 / 30);
  // A drift correction or realignment seeks the video, not the timeline.
  video.dispatchEvent(new Event("seeking"));
  video.present(45, 0.5);
  playback.state.set({ seeks: 1 });
  video.dispatchEvent(new Event("seeking"));
  video.present(50, 1);
  video.present(200, 1 + 1 / 30);
  expect(sent.map(({ time, changed }) => [time, changed])).toEqual([
    [0, false],
    [1 / 30, false],
    [0.5, false],
    [1, true],
    [1 + 1 / 30, false],
  ]);
});
