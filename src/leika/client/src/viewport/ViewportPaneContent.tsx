import React from "react";
import { IMAGE_FIT_OBJECT_FIT, type ImageFit } from "../ClientSettings";
import { MediaImage } from "../components/MediaImage";
import { useObjectUrl } from "../components/useObjectUrl";
import { Spinner } from "../components/ui/spinner";
import { useColorScheme } from "../hooks/useColorScheme";
import { useViewer } from "../ViewerContext";
import { PlaybackControls } from "./PlaybackControls";
import { PlotlyPlot } from "./PlotlyPlot";
import { videoPlaybackKey } from "./videoPlayback";
import {
  displayedViewportPage,
  type ViewportPane,
  type ViewportVideoPane,
  zoomedViewportPaneId,
} from "./ViewportState";

/** What a pane holds, drawn to fill it. Content awaiting a refresh draws
 * nothing. */
export function PaneContent({ pane }: { pane: ViewportPane }) {
  if (pane.refreshPending !== undefined) return null;
  switch (pane.kind) {
    case "empty":
      return null;
    case "image":
      return (
        <PaneImage
          data={pane.props._data}
          type={`image/${pane.props._format}`}
          title={pane.props.title}
          fit={pane.props.fit}
        />
      );
    case "matplotlib":
      // Relayed as SVG: an `img` cannot run script the SVG may carry, and
      // scales the vector without a redraw in Python.
      return (
        <PaneImage
          data={pane.props._svg}
          type="image/svg+xml"
          title={pane.props.title}
          fit="fit"
        />
      );
    case "plotly":
      return (
        <PlotlyPlot
          figureJson={pane.props._plotly_json_str}
          themeTemplates={pane.props._theme_templates}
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
        />
      );
    case "viser":
      return <ViserPane url={pane.props._url} title={pane.props.title} />;
  }
}

/** A picture filling its pane. An update changes the source of one
 * persistent `img`, which keeps showing the previous frame until the next
 * has loaded. A fit the app named wins over the viewer's setting. */
function PaneImage({
  data,
  type,
  title,
  fit,
}: {
  data: BlobPart;
  type: string;
  title: string;
  fit: ImageFit | null;
}) {
  const preferredFit = useViewer().useSettings((state) => state.imageFit);
  const url = useObjectUrl(data, type);
  if (url === null) return null;
  return (
    <MediaImage
      src={url}
      alt={title}
      draggable={false}
      className="block size-full bg-(--leika-media-background) select-none"
      style={{ objectFit: IMAGE_FIT_OBJECT_FIT[fit ?? preferredFit] }}
    />
  );
}

/** A live viser scene: viser's own client in an iframe. Re-pointing the
 * pane, or flipping the theme, which viser reads from its URL, loads a new
 * frame and so resets the scene connection and camera. */
function ViserPane({ url, title }: { url: string; title: string }) {
  const colorScheme = useColorScheme();
  const src = React.useMemo(() => {
    try {
      // `darkMode` is presence-based, so the light theme removes it.
      const parsed = new URL(url, window.location.href);
      if (colorScheme === "dark") parsed.searchParams.set("darkMode", "");
      else parsed.searchParams.delete("darkMode");
      return parsed.toString();
    } catch {
      // Python accepts URLs the browser cannot parse. As a plain src such a
      // target fails to load instead of taking down the workspace.
      return url;
    }
  }, [url, colorScheme]);
  return (
    <div className="absolute inset-0 overflow-hidden bg-card">
      <ViserFrame key={src} src={src} title={title} />
    </div>
  );
}

function ViserFrame({ src, title }: { src: string; title: string }) {
  const [loaded, setLoaded] = React.useState(false);
  return (
    <>
      {/* No sandbox: viser's client needs scripts, web workers and
       * same-origin storage. A cross-origin frame signals load for error
       * pages too and nothing for network failures, so the overlay is
       * best-effort: it clears on load and otherwise stays. */}
      <iframe
        src={src}
        title={title}
        referrerPolicy="no-referrer"
        allow="fullscreen; clipboard-write"
        onLoad={() => setLoaded(true)}
        className="absolute inset-0 block size-full border-0 bg-card"
      />
      {loaded ? null : (
        <div className="absolute inset-0 flex items-center justify-center gap-2 bg-card text-sm text-muted-foreground">
          <Spinner />
          Loading viser…
        </div>
      )}
    </>
  );
}

/** A video and its controls, kept in step with its group's clock. */
const VideoPane = React.memo(function VideoPane({
  pane,
}: {
  pane: ViewportVideoPane;
}) {
  const viewer = useViewer();
  const pageId = viewer.useViewport(
    (state) => displayedViewportPage(state)?.pageId ?? "",
  );
  const key = videoPlaybackKey(pane, pageId);
  const playback = viewer.videoPlayback.get(key);
  const ref = React.useRef<HTMLVideoElement>(null);
  const playerRef = React.useRef<HTMLDivElement>(null);
  const [error, setError] = React.useState(false);
  const { paneId, props: options } = pane;
  // A player hidden behind another pane's zoom pauses like an offscreen one,
  // and catches up when the zoom ends.
  const hiddenByZoom = viewer.useViewport((state) => {
    const zoomed = zoomedViewportPaneId(state);
    return zoomed !== null && zoomed !== paneId;
  });
  const shown = React.useRef(false);
  shown.current = options.visible && !hiddenByZoom;
  const intersecting = React.useRef(false);
  const binding = React.useRef<ReturnType<typeof playback.attach> | null>(null);
  React.useEffect(() => viewer.videoPlayback.retain(key), [viewer, key]);
  React.useEffect(() => {
    const video = ref.current!;
    const attached = playback.attach(paneId, video);
    binding.current = attached;
    const observer = new IntersectionObserver(([entry]) => {
      intersecting.current = entry.isIntersecting;
      attached.visible(entry.isIntersecting && shown.current);
    });
    observer.observe(video);
    return () => {
      observer.disconnect();
      binding.current = null;
      attached.remove();
    };
  }, [playback, paneId]);
  React.useEffect(() => {
    binding.current?.visible(intersecting.current && shown.current);
  }, [hiddenByZoom]);
  return (
    <div ref={playerRef} className="group/video @container relative size-full">
      <video
        ref={ref}
        src={options._url}
        aria-label={options.title}
        muted={options.muted}
        playsInline
        preload="auto"
        onError={() => setError(true)}
        onLoadedData={() => setError(false)}
        className="block size-full bg-(--leika-media-background) object-contain"
      />
      {options.controls && (
        <PlaybackControls
          playback={playback}
          playerRef={playerRef}
          label={options.title}
          grouped={options.sync_group !== null}
        />
      )}
      {error && (
        <p role="alert" className="absolute inset-3">
          Could not play this video. Check its URL and browser codec support.
        </p>
      )}
    </div>
  );
});
