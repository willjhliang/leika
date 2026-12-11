import {
  MaximizeIcon,
  MinimizeIcon,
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

/** The control panel and every fullscreen overlay subscribe to the same controller. */
export function PlaybackControls({
  playback,
  playerRef,
  label: controlLabel,
  grouped = false,
  disabled = false,
}: {
  playback: PlaybackController;
  label: string | null;
  playerRef?: React.RefObject<HTMLDivElement | null>;
  grouped?: boolean;
  disabled?: boolean;
}) {
  const { paused, time, duration, rate, fps, loop, buffering, error } =
    playback.state();
  const [fullscreen, setFullscreen] = React.useState(false);
  React.useEffect(() => {
    const sync = () =>
      setFullscreen(
        playerRef !== undefined &&
          document.fullscreenElement === playerRef.current,
      );
    sync();
    document.addEventListener("fullscreenchange", sync);
    return () => document.removeEventListener("fullscreenchange", sync);
  }, [playerRef]);
  const inPanel = playerRef === undefined;
  const compact = inPanel && controlLabel !== null;
  const label = controlLabel ?? "Playback";
  const status = error
    ? "Could not load content."
    : buffering
      ? "Preparing content…"
      : undefined;
  const fullControls = inPanel || !grouped || fullscreen;
  const canSeek = duration > 0 && !error && !disabled;
  const textSize = inPanel ? "text-xs" : "text-[11px]";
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
      className={
        inPanel
          ? "min-w-0"
          : `absolute right-0 bottom-0 p-1 opacity-0 group-hover/video:opacity-100 [@media(hover:none)]:opacity-100 ${fullControls ? "left-0" : ""}`
      }
    >
      {/* Each item contributes a 6px content inset, giving a 12px visible gap.
          The 24px icon buttons already inset their 12px icons by 6px; the
          speed trigger uses 5px padding plus its 1px transparent border. */}
      <div
        className={`flex min-w-0 items-center rounded-md ${compact ? "h-6" : "h-8"} ${inPanel ? "" : "border bg-card px-1 text-card-foreground shadow-sm"}`}
      >
        {fullControls && (
          <>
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
                {button(
                  "Next frame",
                  <StepForwardIcon fill="currentColor" />,
                  () => playback.step(1),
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
                className={`shrink-0 px-1.5 tabular-nums whitespace-nowrap ${textSize}`}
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
                className={`px-[5px] text-muted-foreground [&>svg]:hidden ${textSize}`}
                aria-label={`${label} playback speed`}
                title="Playback speed"
                disabled={!canSeek}
              >
                <SelectValue>{rate}×</SelectValue>
              </SelectTrigger>
              <SelectContent
                container={fullscreen ? playerRef : undefined}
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
          </>
        )}
        {playerRef &&
          button(
            fullscreen ? "Exit fullscreen" : "Fullscreen",
            fullscreen ? <MinimizeIcon /> : <MaximizeIcon />,
            () =>
              void (
                fullscreen
                  ? document.exitFullscreen()
                  : playerRef.current!.requestFullscreen()
              ).catch(() => {}),
            {
              className: "ml-auto shrink-0",
              disabled: !document.fullscreenEnabled,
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
