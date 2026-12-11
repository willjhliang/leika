import React from "react";
import { Spinner } from "../components/ui/spinner";
import { useColorScheme } from "../hooks/useColorScheme";
import type { ViewportViserPane } from "./ViewportState";

/** A live viser scene: viser's own client in an iframe. Re-pointing the
 * pane, or flipping the theme, which viser reads from its URL, loads a new
 * frame and so resets the scene connection and camera. */
export function ViewportViserRenderer({ pane }: { pane: ViewportViserPane }) {
  const colorScheme = useColorScheme();
  const src = React.useMemo(() => {
    const target = pane.props._url;
    try {
      // `darkMode` is presence-based, so the light theme removes it.
      const url = new URL(target, window.location.href);
      if (colorScheme === "dark") url.searchParams.set("darkMode", "");
      else url.searchParams.delete("darkMode");
      return url.toString();
    } catch {
      // Python accepts URLs the browser cannot parse. As a plain src such a
      // target fails to load instead of taking down the workspace.
      return target;
    }
  }, [pane.props._url, colorScheme]);
  return (
    <div className="absolute inset-0 overflow-hidden bg-card">
      <ViserFrame key={src} src={src} title={pane.props.title} />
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
