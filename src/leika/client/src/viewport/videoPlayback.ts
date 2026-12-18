import { createStore } from "../store";
import type { ViewportState, ViewportVideoPane } from "./ViewportState";
import type { PlaybackState } from "./PlaybackControls";

export type VideoPlaybackState = PlaybackState & {
  /** The group's leading video: its first visible member on this page. */
  leader: HTMLVideoElement | null;
  /** Seeks of the timeline itself: controls, frame steps, native seeks and new
   * sources, but not drift corrections or loop wraps. */
  seeks: number;
};

type Member = {
  video: HTMLVideoElement;
  visible: boolean;
  /** Pending pause and play events the clock caused, by type. */
  automatic: Record<string, number>;
  /** The clock's seeks whose seeking events are pending, in order: whether
   * the media had ended when each began. */
  seeks: boolean[];
  starting: boolean;
  remove: () => void;
};

const MEDIA_EVENTS = (
  "pause play seeking seeked ratechange loadedmetadata loadeddata canplay " +
  "waiting ended error durationchange"
).split(" ");

/** One clock for either a single player or a named group, local to this
 * viewer. Media elements follow the clock; controls never own it. */
export class VideoPlayback {
  readonly state = createStore<VideoPlaybackState>({
    time: 0,
    duration: 0,
    paused: true,
    rate: 1,
    loop: true,
    fps: undefined,
    buffering: false,
    error: false,
    leader: null,
    seeks: 0,
  });
  private expected = new Map<string, ViewportVideoPane>();
  private members = new Map<string, Member>();
  private initialized = false;
  private runningSince: number | null = null;
  private frame: number | null = null;
  private disposed = false;

  configure(panes: Map<string, ViewportVideoPane>): void {
    const first = panes.values().next().value as ViewportVideoPane | undefined;
    const replaced = [...panes].some(([id, { props }]) => {
      const old = this.expected.get(id);
      return old !== undefined && old.props._url !== props._url;
    });
    if (first && !this.initialized) {
      this.state.set({ paused: !first.props.autoplay, loop: first.props.loop });
      this.initialized = true;
    }
    this.expected = panes;
    if (document.hidden) {
      this.freeze();
      this.stop(...this.members.values());
    }
    // Unknown until the clock has videos.
    const fps = first?.props.fps;
    this.state.set({
      fps: [...panes.values()].every((p) => p.props.fps === fps) ? fps : null,
    });
    if (replaced) this.seek(0);
    this.wake();
  }

  attach(
    id: string,
    video: HTMLVideoElement,
  ): { visible: (value: boolean) => void; remove: () => void } {
    this.members.get(id)?.remove();
    const listening = new AbortController();
    const member: Member = {
      video,
      visible: false,
      automatic: { pause: 0, play: 0 },
      seeks: [],
      starting: false,
      remove: () => {
        listening.abort();
        video.pause();
        if (this.members.get(id) === member) this.members.delete(id);
        this.wake();
      },
    };
    // Count the events the clock causes rather than flag them: each seek fires
    // its own seeking event, so an earlier seek's events cannot pass as the user's.
    // Media that reaches its end pauses at once but fires pause later, and a
    // seek in between clears `ended`. A pause event that precedes a pending
    // seek's seeking event was queued before that seek, so the media's state
    // then, not now, says whether its end paused it.
    const onEvent = ({ type }: Event) => {
      if (type === "seeking" && member.seeks.length > 0) member.seeks.shift();
      else if (member.automatic[type] > 0) member.automatic[type]--;
      else if (type === "pause" && !(member.seeks[0] ?? video.ended))
        this.pause();
      else if (type === "play") this.play();
      else if (type === "seeking") this.seek(video.currentTime, video);
      else if (type === "ratechange" && video.playbackRate !== this.rate)
        this.setRate(video.playbackRate);
      this.wake();
    };
    for (const type of MEDIA_EVENTS)
      video.addEventListener(type, onEvent, { signal: listening.signal });
    this.members.set(id, member);
    this.applyRate(member);
    this.wake();
    return {
      visible: (value) => {
        if (value === member.visible) return;
        member.visible = value;
        if (value) this.align(member, this.now());
        else this.stop(member);
        this.wake();
      },
      remove: member.remove,
    };
  }

  play = (): void => {
    if (this.state.get().time >= this.state.get().duration) this.seek(0);
    const { fps, paused, time, duration } = this.state.get();
    // Start from where paused media shows its frame, so starting needs no seek.
    if (paused && fps)
      this.state.set({ time: Math.min(frameMiddle(time, fps), duration) });
    this.state.set({ paused: false });
    this.wake();
  };
  pause = (): void => {
    this.freeze();
    this.state.set({ paused: true, buffering: false });
    this.stop(...this.members.values());
    this.wake();
  };
  seek = (time: number, origin?: HTMLVideoElement): void => {
    this.moveTo(time, origin);
    this.state.set(({ seeks }) => ({ seeks: seeks + 1 }));
  };
  step = (direction: number): void => {
    const { fps } = this.state.get();
    if (!fps) return;
    this.pause();
    this.seek((frameAt(this.state.get().time, fps) + direction) / fps);
  };
  setRate = (rate: number): void => {
    if (!Number.isFinite(rate) || rate <= 0) return;
    this.freeze();
    this.state.set({ rate });
    this.members.forEach((m) => this.applyRate(m));
    this.wake();
  };
  toggleLoop = (): void => {
    this.state.set(({ loop }) => ({ loop: !loop }));
  };

  dispose(): void {
    this.disposed = true;
    if (this.frame !== null) cancelAnimationFrame(this.frame);
    this.frame = null;
    this.members.forEach((m) => m.remove());
    this.state.set({ leader: null });
  }

  /** Whether any page has this clock's videos. */
  get showsVideos(): boolean {
    return this.expected.size > 0;
  }
  private get rate(): number {
    return this.state.get().rate;
  }
  private now(): number {
    const { time } = this.state.get();
    if (this.runningSince === null) return time;
    return time + ((performance.now() - this.runningSince) / 1000) * this.rate;
  }
  private freeze(): void {
    this.state.set({ time: this.now() });
    this.runningSince = null;
  }
  private moveTo(time: number, origin?: HTMLVideoElement): void {
    this.freeze();
    const duration = this.state.get().duration;
    this.state.set({ time: Math.max(0, Math.min(time, duration || time)) });
    this.members.forEach((m) => {
      if (m.video === origin) return;
      this.stop(m);
      this.align(m, this.state.get().time);
    });
    this.wake();
  }
  private stop(...members: Member[]): void {
    for (const { video, automatic } of members) {
      if (video.paused) continue;
      automatic.pause++;
      video.pause();
    }
  }
  private align(member: Member, time: number): void {
    const { video } = member;
    if (video.readyState < 1 || !Number.isFinite(video.duration)) return;
    if (video.seeking) return;
    const { fps, paused } = this.state.get();
    const shown = paused && fps ? frameMiddle(time, fps) : time;
    const target = Math.min(shown, video.duration);
    if (Math.abs(video.currentTime - target) > 0.0001) {
      member.seeks.push(video.ended);
      video.currentTime = target;
    }
  }
  private applyRate({ video }: Member): void {
    if (video.playbackRate !== this.rate) video.playbackRate = this.rate;
  }
  private wake(): void {
    if (this.frame === null && !this.disposed)
      this.frame = requestAnimationFrame(this.tick);
  }

  private tick = (): void => {
    this.frame = null;
    const active: Member[] = [];
    let missing = false;
    let duration = 0;
    for (const [id, pane] of this.expected) {
      const member = this.members.get(id);
      const { visible, loading } = pane.props;
      if (!member) {
        missing ||= visible;
        continue;
      }
      if (Number.isFinite(member.video.duration))
        duration = Math.max(duration, member.video.duration);
      if (visible && (loading || pane.refreshPending !== undefined))
        missing = true;
      else if (visible && member.visible && !document.hidden)
        active.push(member);
      else this.stop(member);
    }
    const error = active.some((m) => m.video.error !== null);
    this.state.set({ leader: active[0]?.video ?? null, duration, error });
    if (duration > 0 && this.now() >= duration) {
      if (this.state.get().loop && !this.state.get().paused) this.moveTo(0);
      else {
        this.pause();
        this.state.set({ time: duration });
      }
    }
    const time = this.now();
    const paused = this.state.get().paused;
    // Ended media has no data past its last frame, so it may report too
    // little data to play on (HAVE_CURRENT_DATA, as Firefox does), but it
    // is not buffering.
    const buffering = ({ video }: Member) =>
      video.seeking || (video.readyState < 3 && !video.ended);
    const blocked = missing || error || active.some(buffering);
    if (paused || blocked || active.length === 0) {
      this.freeze();
      // A single visible decoder already waits on its own seek or buffering;
      // keep its play promise. Several decoders need a pause barrier.
      if (paused || active.length !== 1 || missing || error)
        this.stop(...this.members.values());
      // Metadata can arrive after a seek; align newly loaded members first.
      active.forEach((m) => this.align(m, this.state.get().time));
      this.state.set({ buffering: !paused });
      return;
    }
    // Correct drift through the same seek barrier the timeline uses. Started
    // media play on while a stopped clock waits for every member to start, so
    // until it runs only paused media are measured.
    const running = this.runningSince !== null;
    const drift = (m: Member) =>
      Math.abs(m.video.currentTime - Math.min(time, m.video.duration));
    if (active.some((m) => (running || m.video.paused) && drift(m) > 0.08)) {
      this.moveTo(time);
      this.state.set({ buffering: true });
      return;
    }
    let starting = false;
    const playing: Member[] = [];
    for (const member of active) {
      this.applyRate(member);
      // A decoder can end a few milliseconds before the shared clock; play()
      // would then seek it to zero and restart the group.
      if (time >= member.video.duration || member.video.ended) {
        this.stop(member);
        continue;
      }
      if (member.video.paused && !member.starting) this.start(member);
      starting ||= member.starting;
      playing.push(member);
    }
    if (!running && starting) this.state.set({ buffering: true });
    else {
      // A starting clock picks up where its media are, which a busy page can
      // let play well past its time before this frame runs.
      const from =
        running || playing.length === 0
          ? this.now()
          : Math.min(...playing.map((m) => m.video.currentTime));
      this.state.set({ time: from, buffering: false });
      this.runningSince = performance.now();
    }
    this.wake();
  };
  private start(member: Member): void {
    member.starting = true;
    member.automatic.play++;
    member.video
      .play()
      .catch((error: unknown) => {
        // AbortError is the expected result of a pause or seek during startup.
        if (!(error instanceof DOMException && error.name === "AbortError"))
          this.pause();
      })
      .finally(() => {
        member.starting = false;
        this.wake();
      });
  }
}

/** The frame showing at `time`; a frame's own start, k / fps, maps back to k,
 * also as browsers report media time, to the microsecond. */
export function frameAt(time: number, fps: number): number {
  return Math.floor((time + 1e-6) * fps);
}

/** Where paused media shows the frame at `time`. A seek to a frame's exact
 * start can present the previous frame once the browser rounds the time to
 * its own units; the middle of the frame cannot. */
function frameMiddle(time: number, fps: number): number {
  return (frameAt(time, fps) + 0.5) / fps;
}

/** The clock of a video on `pageId`: its own, or its page's group's. */
export function videoPlaybackKey(
  pane: ViewportVideoPane,
  pageId: string,
): string {
  return pane.props.sync_group === null
    ? JSON.stringify(["pane", pageId, pane.paneId])
    : groupPlaybackKey(pageId, pane.props.sync_group);
}
export function groupPlaybackKey(pageId: string, group: string): string {
  return JSON.stringify(["group", pageId, group]);
}

/** Clocks shared by panes and GUI controls, one per page's group. A clock
 * lives while something retains it or a page has its videos. */
export class VideoPlaybackRegistry {
  private entries = new Map<
    string,
    { clock: VideoPlayback; holders: number }
  >();
  private entry(key: string) {
    if (!this.entries.has(key))
      this.entries.set(key, { clock: new VideoPlayback(), holders: 0 });
    return this.entries.get(key)!;
  }
  get(key: string): VideoPlayback {
    return this.entry(key).clock;
  }
  retain(key: string): () => void {
    const entry = this.entry(key);
    entry.holders++;
    return () => {
      entry.holders--;
      queueMicrotask(() => this.prune());
    };
  }
  reconcile(state: ViewportState): void {
    const groups = new Map<string, Map<string, ViewportVideoPane>>();
    for (const { pageId, panes } of Object.values(state.pages))
      for (const pane of Object.values(panes)) {
        if (pane.kind !== "video") continue;
        const key = videoPlaybackKey(pane, pageId);
        groups.set(key, (groups.get(key) ?? new Map()).set(pane.paneId, pane));
        this.entry(key);
      }
    for (const [key, { clock }] of this.entries)
      clock.configure(groups.get(key) ?? new Map());
    queueMicrotask(() => this.prune());
  }
  private prune(): void {
    for (const [key, { clock, holders }] of this.entries) {
      if (holders > 0 || clock.showsVideos) continue;
      clock.dispose();
      this.entries.delete(key);
    }
  }
  dispose(): void {
    this.entries.forEach(({ clock }) => clock.dispose());
    this.entries.clear();
  }
}
