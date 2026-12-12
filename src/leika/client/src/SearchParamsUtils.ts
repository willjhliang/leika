/** The WebSocket endpoint for a page: its `?websocket=` override, or the
 * server that served the page. */
export function websocketServer(pageUrl: string): string {
  const page = new URL(pageUrl);
  const override = page.searchParams.get("websocket");
  if (override !== null) return override;
  const protocol = page.protocol === "https:" ? "wss:" : "ws:";
  const path = page.pathname === "/" ? "" : page.pathname.replace(/\/$/, "");
  return `${protocol}//${page.host}${path}`;
}

/** Where to fetch `url`, as the server at `server` (its WebSocket endpoint)
 * names it. A root-relative URL, such as an asset's `/leika-assets/...`, is
 * relative to the server's root, which may sit under a path prefix; any other
 * URL is used as it is. */
export function serverUrl(server: string, url: string): string {
  if (!/^\/(?!\/)/.test(url)) return url;
  const root = new URL(server.replace(/^ws/, "http"));
  root.pathname = root.pathname.replace(/(\/index\.html)?\/?$/, "/");
  return new URL(url.slice(1), root).href;
}
