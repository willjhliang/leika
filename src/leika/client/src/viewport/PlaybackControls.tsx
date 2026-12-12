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
import { cn } from "@/lib/utils";
import { RAISED_CONTROL_CLASS } from "../ControlPanel/headerControl";

export interface PlaybackState {
  time: number;
  duration: number;
  paused: boolean;
  rate: number;
  loop: boolean;
  fps: number | null;
  buffering: boolean;
  error: boolean;
}

/** A clock the controls drive: a video group's, or one Python owns. */
export interface PlaybackController {
  state: () => PlaybackState;
  play: () => void;
  pause: () => void;
  seek: (time: number) => void;
  step: (direction: number) => void;
  setRate: (rate: number) => void;
  toggleLoop: () => void;
}

const PLAYBACK_RATES = [0.25, 0.5, 1, 1.5, 2];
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

/** Playback controls in a GUI row, or, with `overlay`, a bar over a lone
 * video pane, raised like the pane's title pill; `className` places it. */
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
  const { paused, time, duration, rate, fps, loop, buffering, error } =
    playback.state();
  const inPanel = !overlay;
  const compact = inPanel && controlLabel !== null;
  const label = controlLabel ?? "Playback";
  const status = error
    ? "Could not load content."
    : buffering
      ? "Preparing content…"
      : undefined;
  const canSeek = duration > 0 && !error && !disabled;
  const button = (
    title: string,
    icon: React.ReactNode,
    onClick: () => void,
    props: React.ComponentProps<typeof Button> = {},
  ) => (
    <Button
      variant="ghost"
      size="icon-xs"
      className="shrink-0"
      aria-label={`${title} ${label}`}
      title={title}
      disabled={!canSeek}
      onClick={onClick}
      {...props}
    >
      {icon}
    </Button>
  );
  const solid = { fill: "currentColor", strokeWidth: 0 };
  return (
    <div
      role="group"
      aria-label={`${label} playback`}
      title={inPanel ? status : undefined}
      className={cn(inPanel && "min-w-0", className)}
    >
      {/* Each item contributes a 6px content inset, giving a 12px visible gap.
          The 24px icon buttons already inset their 12px icons by 6px; the
          speed trigger uses 5px padding plus its 1px transparent border. */}
      <div
        className={cn(
          "flex min-w-0 items-center rounded-full",
          inPanel
            ? compact
              ? "h-6"
              : "h-8"
            : cn(
                RAISED_CONTROL_CLASS,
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
            )}
            {button("Next frame", <StepForwardIcon fill="currentColor" />, () =>
              playback.step(1),
            )}
          </>
        )}
        <div className="min-w-7 flex-1 px-1.5">
          <Slider
            value={[canSeek ? Math.min(time, duration) : 0]}
            min={0}
            max={canSeek ? duration : 1}
            step={fps === null ? 0.1 : 1 / fps}
            largeStep={5}
            disabled={!canSeek}
            getThumbAriaLabel={() => `Seek ${label}`}
            format={{ style: "unit", unit: "second" }}
            onValueChange={(value) =>
              playback.seek(Array.isArray(value) ? value[0] : value)
            }
          />
        </div>
        {!compact && (
          <span
            className="shrink-0 px-1.5 text-xs tabular-nums whitespace-nowrap"
            aria-hidden="true"
            title={`${formatTime(time)} / ${formatTime(duration)}`}
          >
            {formatTime(time)}
            {!inPanel && (
              <span className="@max-[260px]:hidden text-muted-foreground">
                {" "}
                / {formatTime(duration)}
              </span>
            )}
          </span>
        )}
        <Select
          value={rate}
          onValueChange={(value) => {
            if (value !== null) playback.setRate(value);
          }}
        >
          <SelectTrigger
            size="xs"
            variant="ghost"
            className="rounded-full px-[5px] text-xs text-muted-foreground [&>svg]:hidden"
            aria-label={`${label} playback speed`}
            title="Playback speed"
            disabled={!canSeek}
          >
            <SelectValue>{rate}×</SelectValue>
          </SelectTrigger>
          <SelectContent
            side="top"
            align="end"
            alignItemWithTrigger={false}
            className="min-w-20"
          >
            {PLAYBACK_RATES.map((value) => (
              <SelectItem key={value} value={value}>
                {value}×
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {button(
          "Loop",
          <RepeatIcon className={loop ? "" : "opacity-40"} />,
          playback.toggleLoop,
          { "aria-pressed": loop, disabled },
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
