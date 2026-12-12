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
  const { title } = pane.props;
  switch (pane.kind) {
    case "empty":
      return null;
    case "image": {
      const { _data, _format, fit } = pane.props;
      const type = `image/${_format}`;
      return <PaneImage data={_data} type={type} title={title} fit={fit} />;
    }
    case "matplotlib":
      // Relayed as SVG: an `img` cannot run script the SVG may carry, and
      // scales the vector without a redraw in Python.
      return (
        <PaneImage
          data={pane.props._svg}
          type="image/svg+xml"
          title={title}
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
      return <ViserPane url={pane.props._url} title={title} />;
  }
}

/** A picture filling its pane. An update changes the source of one
 * persistent `img`, which keeps showing the previous frame until the next
 * has loaded. A fit the app named wins over the viewer's setting. */
function PaneImage(props: {
  data: BlobPart;
  type: string;
  title: string;
  fit: ImageFit | null;
}) {
  const preferredFit = useViewer().useSettings((state) => state.imageFit);
  const url = useObjectUrl(props.data, props.type);
  return (
    <MediaImage
      src={url}
      alt={props.title}
      draggable={false}
      className="block size-full bg-(--leika-media-background) select-none"
      style={{ objectFit: IMAGE_FIT_OBJECT_FIT[props.fit ?? preferredFit] }}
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
  // Keyed, so each frame shows the overlay until its own load.
  return <ViserFrame key={src} src={src} title={title} />;
}

function ViserFrame({ src, title }: { src: string; title: string }) {
  const [loaded, setLoaded] = React.useState(false);
  return (
    <div className="absolute inset-0 overflow-hidden bg-card">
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
      {!loaded && (
        <div className="absolute inset-0 flex items-center justify-center gap-2 bg-card text-sm text-muted-foreground">
          <Spinner />
          Loading viser…
        </div>
      )}
    </div>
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
  React.useEffect(() => sync.current(), [hiddenByZoom]);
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
