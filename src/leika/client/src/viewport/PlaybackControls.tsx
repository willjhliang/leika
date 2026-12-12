import {
  PauseIcon,
  PlayIcon,
  RepeatIcon,
  StepBackIcon,
  StepForwardIcon,
} from "lucide-react";
import * as React from "react";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import { HintTooltip } from "@/components/common";
import { significant } from "@/components/numberInputUtils";
import { cn } from "@/lib/utils";
import { RAISED_SURFACE_CLASS } from "../ControlPanel/headerControl";

export interface PlaybackState {
  time: number;
  duration: number;
  paused: boolean;
  rate: number;
  loop: boolean;
  /** Frames a second, for frame steps: null when there is no one rate, and
   * undefined while a video clock has yet to learn its videos. */
  fps: number | null | undefined;
  buffering: boolean;
  error: boolean;
}

/** A clock the controls drive: a video group's, or one Python owns. */
export interface PlaybackController {
  /** React hook: a slice of the clock's state, which re-renders only when
   * `equal` (by default `Object.is`) says the slice changed. */
  state: <U>(
    select: (state: PlaybackState) => U,
    equal?: (a: U, b: U) => boolean,
  ) => U;
  play: () => void;
  pause: () => void;
  seek: (time: number) => void;
  step: (direction: number) => void;
  setRate: (rate: number) => void;
  toggleLoop: () => void;
}

const PLAYBACK_RATES = [0.25, 0.5, 1, 1.5, 2];
/** A rate as shown, to at most three significant digits: 0.833×. */
const formatRate = (rate: number) => `${significant(rate, 3)}×`;
function formatTime(seconds: number): string {
  if (!Number.isFinite(seconds)) return "–:––";
  const whole = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  const remainder = String(whole % 60).padStart(2, "0");
  return hours
    ? `${hours}:${String(minutes).padStart(2, "0")}:${remainder}`
    : `${minutes}:${remainder}`;
}

/** What the bar shows of the clock, all but the time, which a playing clock
 * changes every frame: the seek bar and clock follow it at their own steps. */
const BAR_STATE = [
  "paused",
  "duration",
  "rate",
  "fps",
  "loop",
  "buffering",
  "error",
] as const;
const sameBarState = (a: PlaybackState, b: PlaybackState) =>
  BAR_STATE.every((key) => Object.is(a[key], b[key]));

/** Playback controls in a GUI row, or, with `overlay`, a bar over a lone
 * video pane, raised like the pane's title pill; `className` places it. The
 * bar sheds the duration, frame steps, speed, time and then loop as its pane
 * narrows, keeping play and seek. Controls are named for `label`, when there
 * is one. */
export function PlaybackControls({
  playback,
  overlay = false,
  label: controlLabel,
  disabled = false,
  className,
}: {
  playback: PlaybackController;
  label: string | null;
  overlay?: boolean;
  disabled?: boolean;
  className?: string;
}) {
  const { paused, duration, rate, fps, loop, buffering, error } =
    playback.state((state) => state, sameBarState);
  const inPanel = !overlay;
  const compact = inPanel && controlLabel !== null;
  const named = (action: string) =>
    controlLabel === null ? action : `${action} ${controlLabel}`;
  const status = error
    ? "Could not load content."
    : buffering
      ? "Preparing content…"
      : undefined;
  const canSeek = duration > 0 && !error && !disabled;
  /** An icon button, which says `action` in the shell's tooltip. */
  const button = (
    action: string,
    icon: React.ReactNode,
    onClick: () => void,
    { className: place, ...props }: React.ComponentProps<typeof Button> = {},
  ) => (
    <HintTooltip hint={action}>
      <Button
        variant="ghost"
        size="icon-xs"
        className={cn("shrink-0", place)}
        aria-label={named(action)}
        disabled={!canSeek}
        onClick={onClick}
        {...props}
      >
        {icon}
      </Button>
    </HintTooltip>
  );
  // Frame steps go first in a narrow pane. While a video clock has yet to
  // learn its frame rate, they hold their place, disabled, so the row does
  // not reflow when it arrives.
  const stepClass = overlay ? "@max-[240px]:hidden" : undefined;
  const stepDisabled = !canSeek || fps === undefined;
  const solid = { fill: "currentColor", strokeWidth: 0 };
  return (
    <div
      role="group"
      aria-label={
        controlLabel === null ? "Playback" : `${controlLabel} playback`
      }
      title={inPanel ? status : undefined}
      className={cn(inPanel && "min-w-0", className)}
    >
      {/* Each item contributes a 6px content inset, giving a 12px visible gap.
          The 24px icon buttons already inset their 12px icons by 6px; the
          speed trigger uses 5px padding plus its 1px transparent border, and
          its tint is round, like theirs. */}
      <div
        className={cn(
          "flex min-w-0 items-center rounded-full",
          inPanel
            ? compact
              ? "h-6"
              : "h-8"
            : cn(
                RAISED_SURFACE_CLASS,
                "h-(--leika-header-control) flex-1 px-1 text-card-foreground",
              ),
        )}
      >
        {button(
          paused ? "Play" : "Pause",
          paused ? <PlayIcon {...solid} /> : <PauseIcon {...solid} />,
          paused ? playback.play : playback.pause,
        )}
        {!compact && fps !== null && (
          <>
            {button(
              "Previous frame",
              <StepBackIcon fill="currentColor" />,
              () => playback.step(-1),
              { className: stepClass, disabled: stepDisabled },
            )}
            {button(
              "Next frame",
              <StepForwardIcon fill="currentColor" />,
              () => playback.step(1),
              { className: stepClass, disabled: stepDisabled },
            )}
          </>
        )}
        <div className="min-w-7 flex-1 px-1.5">
          <SeekSlider
            playback={playback}
            name={named("Seek")}
            duration={duration}
            step={fps ? 1 / fps : 0.1}
            disabled={!canSeek}
          />
        </div>
        {!compact && (
          <Clock playback={playback} duration={duration} overlay={overlay} />
        )}
        <Select
          value={rate}
          onValueChange={(value) => {
            if (value !== null) playback.setRate(value);
          }}
        >
          <HintTooltip hint="Playback speed">
            <SelectTrigger
              size="xs"
              variant="ghost"
              className={cn(
                "rounded-full corner-round px-[5px] text-xs text-muted-foreground [&>svg]:hidden",
                overlay && "@max-[200px]:hidden",
              )}
              aria-label={
                controlLabel === null
                  ? "Playback speed"
                  : `${controlLabel} playback speed`
              }
              disabled={!canSeek}
            >
              <SelectValue>{formatRate(rate)}</SelectValue>
            </SelectTrigger>
          </HintTooltip>
          <SelectContent
            side="top"
            align="end"
            alignItemWithTrigger={false}
            className="min-w-20"
          >
            {PLAYBACK_RATES.map((value) => (
              <SelectItem key={value} value={value}>
                {formatRate(value)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {button(
          "Loop",
          <RepeatIcon className={loop ? "" : "opacity-40"} />,
          playback.toggleLoop,
          {
            "aria-pressed": loop,
            className: overlay ? "@max-[100px]:hidden" : undefined,
          },
        )}
      </div>
      {inPanel && status && (
        <p role="status" className="sr-only">
          {status}
        </p>
      )}
    </div>
  );
}

/** The seek bar, which follows a playing clock only as far as its step. */
function SeekSlider({
  playback,
  name,
  duration,
  step,
  disabled,
}: {
  playback: PlaybackController;
  name: string;
  duration: number;
  step: number;
  disabled: boolean;
}) {
  const time = playback.state(
    (state) => state.time,
    (a, b) => Math.round(a / step) === Math.round(b / step),
  );
  return (
    <Slider
      value={[disabled ? 0 : Math.min(time, duration)]}
      min={0}
      max={disabled ? 1 : duration}
      step={step}
      largeStep={5}
      disabled={disabled}
      getThumbAriaLabel={() => name}
      format={{ style: "unit", unit: "second" }}
      onValueChange={(value) =>
        playback.seek(Array.isArray(value) ? value[0] : value)
      }
    />
  );
}

/** The time, in whole seconds, so it changes once a second; over a pane, the
 * duration too, until the pane is too narrow. */
function Clock({
  playback,
  duration,
  overlay,
}: {
  playback: PlaybackController;
  duration: number;
  overlay: boolean;
}) {
  const time = formatTime(playback.state((state) => Math.floor(state.time)));
  return (
    <span
      className={cn(
        "flex shrink-0 px-1.5 text-xs tabular-nums whitespace-nowrap",
        overlay && "@max-[150px]:hidden",
      )}
      aria-hidden="true"
      title={`${time} / ${formatTime(duration)}`}
    >
      {/* As wide as the duration, the longest time it shows, so the seek bar
       * keeps its width as the time gains a digit. */}
      <span className="grid justify-items-end">
        <span className="[grid-area:1/1]">{time}</span>
        <span className="invisible [grid-area:1/1]">
          {formatTime(duration)}
        </span>
      </span>
      {overlay && (
        <span className="@max-[260px]:hidden text-muted-foreground">
          &nbsp;/ {formatTime(duration)}
        </span>
      )}
    </span>
  );
}
