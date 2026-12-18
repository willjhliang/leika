import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { VideoPlayback } from "./videoPlayback";
import type { ViewportVideoPane } from "./ViewportState";

// Deterministic media: the browser suite exercises real decoding, seeking,
// visibility and independent clients.
class Media extends EventTarget {
  paused = true;
  readyState = 4;
  duration = 5;
  error = null;
  ended = false;
  playbackRate = 1;
  seeking = false;
  time = 0;
  binding!: ReturnType<VideoPlayback["attach"]>;
  get currentTime() {
    return this.time;
  }
  set currentTime(value: number) {
    this.time = value;
    if (this.ended) [this.ended, this.readyState] = [false, 4];
    this.seeking = true;
    this.dispatchEvent(new Event("seeking"));
  }
  /** Playback reaching the end pauses the media, which then has its last
   * frame and no data past it (HAVE_CURRENT_DATA), as the HTML spec says. */
  end() {
    [this.ended, this.paused, this.readyState] = [true, true, 2];
    this.dispatchEvent(new Event("pause"));
    this.dispatchEvent(new Event("ended"));
  }
  finishSeek() {
    this.seeking = false;
    this.dispatchEvent(new Event("seeked"));
  }
  play() {
    this.paused = false;
    this.dispatchEvent(new Event("play"));
    return Promise.resolve();
  }
  pause() {
    if (this.paused) return;
    this.paused = true;
    this.dispatchEvent(new Event("pause"));
  }
}
const pane = (id: string, url = "/clip.mp4", fps = 10) =>
  ({
    kind: "video",
    paneId: id,
    props: { _url: url, autoplay: true, loop: true, fps, visible: true },
  }) as ViewportVideoPane;

let clock: number;
let frame: FrameRequestCallback | null;
let playback: VideoPlayback;
let videos: Media[];
beforeEach(() => {
  [clock, frame, videos] = [0, null, []];
  vi.stubGlobal("document", { hidden: false });
  vi.stubGlobal("requestAnimationFrame", (next: FrameRequestCallback) => {
    frame = next;
    return 1;
  });
  vi.stubGlobal("cancelAnimationFrame", () => (frame = null));
  vi.spyOn(performance, "now").mockImplementation(() => clock);
  playback = new VideoPlayback();
});
afterEach(() => {
  playback.dispose();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

/** Run one animation frame per entry, each after that many seconds of media. */
async function frames(...seconds: number[]) {
  for (const elapsed of seconds) {
    clock += elapsed * 1000;
    for (const v of videos.filter((v) => !v.paused)) {
      v.time = Math.min(v.duration, v.time + elapsed * v.playbackRate);
      if (v.time === v.duration) v.end();
    }
    const callback = frame;
    frame = null;
    callback?.(clock);
    await Promise.resolve();
    await Promise.resolve();
  }
}
function configure(...panes: ViewportVideoPane[]) {
  playback.configure(new Map(panes.map((pane) => [pane.paneId, pane])));
}
/** Attach a visible video to each pane id. */
function attach(...ids: string[]): Media[] {
  return ids.map((id) => {
    const video = new Media();
    videos.push(video);
    video.binding = playback.attach(id, video as unknown as HTMLVideoElement);
    video.binding.visible(true);
    return video;
  });
}
/** Declare the panes and attach a visible video to each. */
function start(...panes: ViewportVideoPane[]): Media[] {
  configure(...panes);
  return attach(...panes.map((pane) => pane.paneId));
}
const playing = (...media: Media[]) => media.map((v) => !v.paused);

it("waits for every declared visible member and freezes the clock during buffering", async () => {
  configure(pane("a"), pane("b"));
  const [a] = attach("a");
  await frames(0);
  expect(a.paused).toBe(true);
  const [b] = attach("b");
  await frames(0, 0, 0.2);
  expect(playing(a, b)).toEqual([true, true]);
  b.readyState = 2;
  b.dispatchEvent(new Event("waiting"));
  await frames(0);
  const time = playback.state.get().time;
  expect(playing(a, b)).toEqual([false, false]);
  await frames(2);
  expect(playback.state.get().time).toBe(time);
  b.readyState = 4;
  b.dispatchEvent(new Event("canplay"));
  await frames(0, 0, 0.1);
  expect(playback.state.get().time).toBeCloseTo(time + 0.1);
});

it("seeks every member while paused, waits for seek completion, and steps at declared fps", async () => {
  const [a, b] = start(pane("a"), pane("b"));
  await frames(0, 0);
  playback.pause();
  playback.seek(2);
  // Paused media shows frame 20 from its middle, at 10 fps.
  expect([a.currentTime, b.currentTime]).toEqual([2.05, 2.05]);
  playback.play();
  a.finishSeek();
  await frames(0);
  expect(a.paused).toBe(true);
  b.finishSeek();
  await frames(0, 0);
  expect(playing(a, b)).toEqual([true, true]);
  playback.step(1);
  expect(playback.state.get()).toMatchObject({ time: 2.1, paused: true });
  expect([a.currentTime, b.currentTime]).toEqual([2.15, 2.15]);
});

it("resynchronizes a hidden member and corrects drift without changing the chosen speed", async () => {
  const [a, b] = start(pane("a"), pane("b"));
  await frames(0, 0);
  b.binding.visible(false);
  await frames(0.3);
  expect(playing(a, b)).toEqual([true, false]);
  b.binding.visible(true);
  expect(b.currentTime).toBeCloseTo(a.currentTime);
  b.finishSeek();
  await frames(0, 0);
  playback.setRate(2);
  await frames(0, 0.1);
  b.time -= 0.2; // A delayed decoder falls behind without an application seek.
  await frames(0);
  expect(playing(a, b)).toEqual([false, false]);
  expect(b.currentTime).toBeCloseTo(a.currentTime);
  expect(playback.state.get().rate).toBe(2);
});

it("starts the clock from where its media have played to on a busy page", async () => {
  const [a, b] = start(pane("a"), pane("b"));
  // Media play from play(), but a busy page settles its promise, and runs
  // the frame that starts the clock, only later.
  const settle: (() => void)[] = [];
  for (const video of [a, b])
    video.play = () => {
      video.paused = false;
      video.dispatchEvent(new Event("play"));
      return new Promise<void>((resolve) => settle.push(resolve));
    };
  await frames(0, 0.2);
  expect(playing(a, b)).toEqual([true, true]);
  settle.forEach((resolve) => resolve());
  await frames(0.1, 0);
  expect(playing(a, b)).toEqual([true, true]);
  expect(playback.state.get().time).toBeCloseTo(0.3);
  await frames(0.5);
  expect(playing(a, b)).toEqual([true, true]);
  expect(playback.state.get().time).toBeCloseTo(0.8);
  expect(a.currentTime).toBeCloseTo(0.8);
  expect(b.currentTime).toBeCloseTo(0.8);
});

it("holds shorter media until the common end then loops through one seek barrier", async () => {
  const [a, b] = start(pane("a"), pane("b"));
  a.duration = 1;
  await frames(0, 0, 1.1);
  expect(a.currentTime).toBe(1);
  expect(playing(a, b)).toEqual([false, true]);
  await frames(4);
  expect([a.currentTime, b.currentTime]).toEqual([0, 0]);
  expect(playing(a, b)).toEqual([false, false]);
  a.finishSeek();
  b.finishSeek();
  await frames(0, 0);
  expect(playing(a, b)).toEqual([true, true]);
});

it("replaces sources at zero, retains pause and speed, and releases media on disposal", async () => {
  const [video] = start(pane("a"));
  await frames(0, 0, 0.4);
  playback.pause();
  playback.setRate(0.5);
  configure(pane("a", "/new.mp4"));
  expect(playback.state.get()).toMatchObject({
    time: 0,
    paused: true,
    rate: 0.5,
  });
  playback.dispose();
  expect(video.paused).toBe(true);
  expect(frame).toBeNull();
});

it("lets the common clock finish when a decoder ends slightly early", async () => {
  const [video] = start(pane("a"));
  video.duration = 2;
  playback.toggleLoop();
  await frames(0, 0, 1.99);
  video.time = 2;
  video.end();
  const play = vi.spyOn(video, "play");
  await frames(0);
  expect(play).not.toHaveBeenCalled();
  expect(video.currentTime).toBe(2);
  await frames(0.02);
  expect(playback.state.get()).toMatchObject({ time: 2, paused: true });
});

/** Queue a video's events until the returned function delivers them, as a
 * busy page can run animation frames before it dispatches media events. */
function hold(video: Media): () => void {
  const held: Event[] = [];
  video.dispatchEvent = (event: Event) => held.push(event) > 0;
  return () => {
    video.dispatchEvent = EventTarget.prototype.dispatchEvent;
    held.forEach((event) => video.dispatchEvent(event));
  };
}

it("judges a late pause by whether the media had ended when it paused", async () => {
  const [video] = start(pane("a"));
  await frames(0, 0);
  // The loop wraps before the end's pause event arrives.
  let release = hold(video);
  await frames(5);
  expect(video.currentTime).toBe(0);
  release();
  video.finishSeek();
  await frames(0, 0);
  expect(playing(video)).toEqual([true]);
  expect(playback.state.get().paused).toBe(false);
  // A viewer's pause still pauses the clock when it arrives after a wrap.
  await frames(4.9);
  release = hold(video);
  video.pause();
  await frames(0.2);
  expect(video.currentTime).toBe(0);
  release();
  expect(playback.state.get().paused).toBe(true);
});

it("freezes immediately on tab hiding and disables stepping for mixed frame rates", async () => {
  const panes = [pane("a"), pane("b", "/clip.mp4", 30)];
  start(...panes);
  await frames(0, 0, 0.2);
  expect(playback.state.get().fps).toBeNull();
  vi.stubGlobal("document", { hidden: true });
  configure(...panes);
  expect(playing(...videos)).toEqual([false, false]);
  const time = playback.state.get().time;
  await frames(10);
  expect(playback.state.get().time).toBe(time);
});

it("knows no frame rate until the displayed page shows its videos", () => {
  expect(playback.state.get().fps).toBeUndefined();
  configure(pane("a"), pane("b"));
  expect(playback.state.get().fps).toBe(10);
  configure();
  expect(playback.state.get().fps).toBeUndefined();
});

it("keeps the latest seek when an earlier seek's events arrive late", async () => {
  const [a] = start(pane("a"));
  await frames(0, 0);
  playback.pause();
  // Media events are queued tasks; hold them to deliver after later seeks.
  const held: Event[] = [];
  const deliver = EventTarget.prototype.dispatchEvent.bind(a);
  a.dispatchEvent = (event: Event) => held.push(event) > 0;
  playback.seek(1);
  a.seeking = false; // Seek 1 is done; its seeked event is still queued.
  held.push(new Event("seeked"));
  playback.seek(2);
  playback.seek(3); // Seek 2 is in flight, so this one waits for it.
  held.forEach((event) => deliver(event));
  expect(playback.state.get().time).toBe(3);
  a.finishSeek();
  await frames(0);
  expect(a.currentTime).toBe(3.05);
});
