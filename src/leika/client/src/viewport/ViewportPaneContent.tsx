import React from "react";
import { CircleAlert } from "lucide-react";
import { type ContentFit, OBJECT_FIT } from "../ClientSettings";
import { cn } from "../lib/utils";
import { MediaImage } from "../components/MediaImage";
import { useObjectUrl } from "../components/useObjectUrl";
import { Spinner } from "../components/ui/spinner";
import { type ColorScheme, useColorScheme } from "../hooks/useColorScheme";
import { serverUrl } from "../SearchParamsUtils";
import { useViewer } from "../ViewerContext";
import { PlaybackControls } from "./PlaybackControls";
import { PANE_OVERLAY_ROW } from "./paneOverlay";
import { PlotlyPlot } from "./PlotlyPlot";
import { videoPlaybackKey } from "./videoPlayback";
import {
  type ViewportPane,
  type ViewportVideoPane,
  zoomedViewportPaneId,
} from "./ViewportState";
import { useViewportPage } from "./ViewportPageContext";

/** A pane's status overlay, hiding its content: a spinner and what is
 * loading, when that is known, or an alert icon and what failed. A live
 * region reads its text, so a load with no message says "Loading…" to screen
 * readers alone. */
export function PaneStatus({
  message,
  failed = false,
  className,
}: {
  message: string | null;
  failed?: boolean;
  className?: string;
}) {
  const Icon = failed ? CircleAlert : Spinner;
  return (
    <div
      data-viewport-pane-loading={failed ? undefined : ""}
      role={failed ? "alert" : "status"}
      className={cn(
        "absolute inset-0 flex items-center justify-center gap-2 bg-card p-4 text-center text-sm text-muted-foreground",
        className,
      )}
    >
      <Icon aria-hidden="true" className="size-3.5 shrink-0" />
      <span className={cn("min-w-0 wrap-anywhere", !message && "sr-only")}>
        {message || "Loading…"}
      </span>
    </div>
  );
}

/** What a pane holds, drawn to fill it and labeled `name`. Content awaiting
 * a refresh stays mounted under the pane's loading overlay, so a scene, plot
 * or player does not reload. */
export function PaneContent({
  pane,
  name,
}: {
  pane: ViewportPane;
  name: string;
}) {
  switch (pane.kind) {
    case "empty":
      return null;
    case "image": {
      const { _data, _format, fit } = pane.props;
      const type = `image/${_format}`;
      return <PaneImage data={_data} type={type} title={name} fit={fit} />;
    }
    case "matplotlib":
      // Relayed as SVG: an `img` cannot run script the SVG may carry, and
      // scales the vector without a redraw in Python. A figure always fits,
      // whatever the Content fit setting: cropping or stretching a plot
      // would distort its axes.
      return (
        <PaneImage
          data={pane.props._svg}
          type="image/svg+xml"
          title={name}
          fit="fit"
        />
      );
    case "plotly":
      return (
        <PlotlyPlot
          figureJson={pane.props._plotly_json_str}
          inPane
          className="absolute inset-0 overflow-hidden bg-card"
        />
      );
    case "video":
      // A new media source or clock gets its own element, so queued native
      // events from the previous owner cannot change the new controller's
      // playback intent.
      return (
        <VideoPane
          key={JSON.stringify([pane.props._url, pane.props.sync_group])}
          pane={pane}
          name={name}
        />
      );
    case "viser":
      return (
        <ViserPane key={pane.props._url} url={pane.props._url} title={name} />
      );
  }
}

/** The CSS `object-fit` for a pane's image or video: the fit the app named,
 * or else the viewer's Content fit setting. */
function useObjectFit(fit: ContentFit | null) {
  const preferred = useViewer().useSettings((state) => state.contentFit);
  return OBJECT_FIT[fit ?? preferred];
}

/** A picture filling its pane. An update changes the source of one
 * persistent `img`, which keeps showing the previous frame until the next
 * has loaded. */
function PaneImage(props: {
  data: BlobPart;
  type: string;
  title: string;
  fit: ContentFit | null;
}) {
  const objectFit = useObjectFit(props.fit);
  const url = useObjectUrl(props.data, props.type);
  return (
    <MediaImage
      src={url}
      alt={props.title}
      draggable={false}
      className="block size-full bg-card select-none"
      style={{ objectFit }}
    />
  );
}

/** A live Viser scene: Viser's own client in an iframe. Keyed on its URL,
 * so re-pointing the pane loads a new frame and so resets the scene
 * connection and camera. Viser reads its theme from its URL once, as it
 * starts, so a frame keeps the theme it loaded in: flipping the theme reloads
 * nothing, and the next frame loads in the theme of its time. */
function ViserPane({ url, title }: { url: string; title: string }) {
  const { server } = useViewer();
  const { active } = useViewportPage();
  const colorScheme = useColorScheme();
  const [src] = React.useState(() => viserSrc(server, url, colorScheme));
  const [loaded, setLoaded] = React.useState(false);
  const frame = React.useRef<HTMLIFrameElement>(null);
  React.useEffect(() => reportHidden(frame.current, !active), [active, loaded]);
  return (
    <div className="absolute inset-0 overflow-hidden bg-card">
      {/* No sandbox: Viser's client needs scripts, web workers and
       * same-origin storage. A cross-origin frame signals load for error
       * pages too and nothing for network failures, so the overlay is
       * best-effort: it clears on load and otherwise stays. */}
      <iframe
        ref={frame}
        src={src}
        title={title}
        referrerPolicy="no-referrer"
        allow="fullscreen; clipboard-write"
        onLoad={() => setLoaded(true)}
        className="absolute inset-0 block size-full border-0 bg-card"
      />
      {!loaded && <PaneStatus message="Loading Viser…" />}
    </div>
  );
}

/** Marks a hidden page's frame document hidden, as a hidden tab's is. A
 * hidden page runs no animation frames, and Viser holds each update for the
 * next one unless its document is hidden, when it applies the update as it
 * arrives: so a streaming scene's memory stays flat instead of growing until
 * the page shows. Only a proxied, same-origin frame's document is reachable. */
function reportHidden(frame: HTMLIFrameElement | null, hidden: boolean) {
  const document = frame?.contentDocument;
  if (!document) return;
  if (hidden)
    Object.defineProperty(document, "hidden", {
      configurable: true,
      get: () => true,
    });
  else Reflect.deleteProperty(document, "hidden");
}

/** The frame source for the Viser scene at `url`, in `colorScheme`. */
function viserSrc(server: string, url: string, colorScheme: ColorScheme) {
  try {
    // `darkMode` is presence-based, so the light theme leaves it out.
    const parsed = new URL(serverUrl(server, url));
    if (colorScheme === "dark") parsed.searchParams.set("darkMode", "");
    else parsed.searchParams.delete("darkMode");
    return parsed.toString();
  } catch {
    // Python accepts URLs the browser cannot parse. As a plain src such a
    // target fails to load instead of taking down the workspace.
    return url;
  }
}

/** A video, kept in step with its group's clock, and its playback bar: a lone
 * video's own, or its group's when the member asks for one. */
const VideoPane = React.memo(function VideoPane({
  pane,
  name,
}: {
  pane: ViewportVideoPane;
  name: string;
}) {
  const viewer = useViewer();
  const { pageId, active, useViewport } = useViewportPage();
  const key = videoPlaybackKey(pane, pageId);
  const playback = viewer.videoPlayback.get(key);
  const ref = React.useRef<HTMLVideoElement>(null);
  const [error, setError] = React.useState(false);
  const { paneId, props: options } = pane;
  const objectFit = useObjectFit(options.fit);
  // A player on a hidden page, or behind another pane's zoom, pauses like an
  // offscreen one, and catches up when it shows again.
  const hiddenByZoom = useViewport((state) => {
    const zoomed = zoomedViewportPaneId(state, pageId);
    return zoomed !== null && zoomed !== paneId;
  });
  const shown = React.useRef(false);
  shown.current = active && options.visible && !hiddenByZoom;
  const sync = React.useRef(() => {});
  React.useEffect(() => viewer.videoPlayback.retain(key), [viewer, key]);
  React.useEffect(() => {
    const attached = playback.attach(paneId, ref.current!);
    let intersecting = false;
    sync.current = () => attached.visible(intersecting && shown.current);
    const observer = new IntersectionObserver(([entry]) => {
      intersecting = entry.isIntersecting;
      sync.current();
    });
    observer.observe(ref.current!);
    return () => {
      observer.disconnect();
      sync.current = () => {};
      attached.remove();
    };
  }, [playback, paneId]);
  React.useEffect(() => sync.current(), [hiddenByZoom, active]);
  return (
    <div className="@container relative size-full">
      <video
        ref={ref}
        src={serverUrl(viewer.server, options._url)}
        aria-label={name}
        muted={options.muted}
        playsInline
        preload="auto"
        onError={() => setError(true)}
        onLoadedData={() => setError(false)}
        className="block size-full bg-card"
        style={{ objectFit }}
      />
      {error ? (
        <PaneStatus
          failed
          message="Could not play this video. Check its URL and browser codec support."
        />
      ) : (
        // A group's bar is its `add_video_controls` row in the panel unless a
        // member asks for one; it drives the shared playback either way.
        (options.controls ?? options.sync_group === null) && (
          <PlaybackControls
            playback={playback}
            label={name}
            overlay
            className={cn(PANE_OVERLAY_ROW, "bottom-0 reveal-overlay")}
          />
        )
      )}
    </div>
  );
});
