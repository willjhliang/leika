---
title: Remote access
description: Reach a server from another machine: port forwarding, passwords, share tunnels and mesh VPNs.
---

A server binds to `0.0.0.0` by default, on port `8080` or the next free one
(`server.port`), so other machines on the network can reach it although the
printed URL says `localhost`; `Server(host="127.0.0.1")` keeps it local. To
open a server running on another machine, forward its port over SSH
(`ssh -L 8080:localhost:8080 your_server`, with the port it printed) and open
the printed URL on your own machine.

## Allowed hosts

A wildcard bind accepts localhost and IP-literal URLs. Allow any other name a
browser uses, such as a DNS, mDNS or Tailscale name, explicitly:

```python
server = leika.Server(allowed_hosts=["camera.local", "demo.tailnet-name.ts.net"])
```

This blocks DNS rebinding, where a hostile page points its own name at the
server to use a browser as a local-network proxy. A browser's `Origin`, when
sent, must also match the URL's scheme, hostname and port, which blocks
cross-site websocket hijacking. Entries are hostnames or IP literals, without
schemes, ports, paths or wildcards; list both the short and the full name if
browsers use both. An explicit DNS bind accepts its own name.

To allow names for every server, list them in
`~/.config/leika/allowed_hosts.json` (or
`$XDG_CONFIG_HOME/leika/allowed_hosts.json`):

```json
["machine-name", "machine-name.tailnet-name.ts.net"]
```

`Server()` reads this file when `allowed_hosts` is `None`, so restart servers
after editing it; a list passed in replaces it, and `[]` ignores it. A
malformed or unreadable file fails startup with its path and cause. A
`403 FORBIDDEN` from a tailnet URL while localhost works usually means the
tailnet name is not allowed.

## Password protection

```python
server = leika.Server(password="hunter2")
```

With a password, the server refuses unauthenticated HTTP requests and
websockets. Browsers get a login page, where the password earns a session
cookie. Scripts can send the password, URL-encoded, in a header instead:

```bash
curl -H "x-leika-password: hunter2" http://localhost:8080/
```

## Share tunnels

```python
server = leika.Server(host="127.0.0.1", share=True)
```

`share=True` opens a [Cloudflare quick
tunnel](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/)
and prints a public URL:

```text
Leika listening at http://127.0.0.1:8080
Leika share URL: https://drop-formal-lake-born.trycloudflare.com
Leika password (auto-generated): mV4nP-xq2Lw9
```

Open the share URL from any machine and log in. The tunnel is an outbound
connection to Cloudflare's edge, so it works from behind NATs, firewalls and
VPNs, and browsers reach the edge over TLS, so the websocket is `wss://`. It
needs the `cloudflared` binary on the `PATH`: `brew install cloudflared` on
macOS, or see Cloudflare's
[downloads](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/).
If the tunnel fails to start, the server prints why and keeps serving locally.

Because the URL is public, sharing always requires a password, generated if
none is passed and printed unless `verbose=False`, and a loopback `host`, so localhost and the tunnel
are the only ways in. The URL is new each run, lives as long as the server,
and is available as `server.share_url`. Cloudflare may answer with error 530
for a few seconds before it starts serving. Quick tunnels are Cloudflare's
free, anonymous tier, with no uptime promise. Leika refuses requests carrying
`X-Forwarded-Proto` or `X-Forwarded-Host` except through the tunnel
`share=True` opened, so another tunnel or proxy that sets them cannot stand in.

## Mesh VPNs

When every viewing machine is yours, a mesh VPN such as
[Tailscale](https://tailscale.com) beats a share tunnel: traffic stays
end-to-end encrypted and nothing is published. Install Tailscale on both
machines, log in to the same account, allow the server machine's tailnet name,
and open the server at that name:

```python
server = leika.Server(host="0.0.0.0", allowed_hosts=["machine-name.tailnet-name.ts.net"])
```

Without root, run the static binaries from `$HOME`:

```bash
mkdir -p ~/tailscale ~/.tailscale && cd ~/tailscale
TAILSCALE_VERSION=1.102.2  # Recheck https://pkgs.tailscale.com/stable/
TAILSCALE_SHA256=ad2cde12f8de95f7b93a1e0401e652291c603d42b9d60a33fb1741eb38ab04d8
TAILSCALE_ARCHIVE="tailscale_${TAILSCALE_VERSION}_amd64.tgz"
curl -fsSLo "$TAILSCALE_ARCHIVE" \
  "https://pkgs.tailscale.com/stable/$TAILSCALE_ARCHIVE"
printf '%s  %s\n' "$TAILSCALE_SHA256" "$TAILSCALE_ARCHIVE" | sha256sum -c -
tar xzf "$TAILSCALE_ARCHIVE" --strip-components=1
nohup ./tailscaled --tun=userspace-networking \
  --statedir="$HOME/.tailscale" --socket="$HOME/.tailscale/tailscaled.sock" \
  > "$HOME/.tailscale/tailscaled.log" 2>&1 &
./tailscale --socket="$HOME/.tailscale/tailscaled.sock" up  # prints a login URL
```

Userspace mode proxies inbound tailnet connections to localhost, so bind to
`127.0.0.1` and still allow the tailnet name. Set a password too: it separates
the server from everything else on the tailnet.

## Security model

The gate, made of the host, origin and password checks, guarantees the
following without relying on secret code:

- With a password set, every request authenticates before any workspace or
  client content or websocket is served; only the login page, which carries its
  fonts inline, comes first.
- Password and session-token comparisons are constant-time. The session token
  is 256 random bits minted per process, so a restart signs everyone out.
- Wrong guesses are throttled globally, to ten a minute across every place a
  password is accepted, so online brute force cannot outrun even a modest
  password. Established sessions keep working during a lockout.
- Every HTTP and websocket request passes the host and origin checks above. The
  session cookie is `HttpOnly` and `SameSite=Lax`, and `Secure` over TLS.
- Responses forbid MIME sniffing, referrers and cross-origin resource loads.
  Behind a password, browsers keep only public code: the client's own files and
  Plotly's runtime, the same for every app and named by their content hash.
  Every response that carries the app's data, from the page to registered
  assets, is `no-store`, and no CDN stores any response.
- Framing is denied unless `Server(allow_embedding=True)`, which notebook
  `show()` needs and which relaxes no other check. Proxied Viser routes allow
  same-origin framing only.
- `server.panes.add_viser(viser_server)` proxies a local Viser server's HTTP
  and websocket traffic through the gate. Bind Viser to `127.0.0.1`: Leika
  refuses one listening elsewhere, except that a server without a password
  also accepts all interfaces (`0.0.0.0` or `::`). Clients cannot
  request a Viser share tunnel through the proxy. Plain URL embeds are outside
  the gate.

What it cannot promise:

- **A Leika server is trusted application code.** The protocol lets the server
  run JavaScript and render HTML in the page, so open only servers whose
  operator and program you trust: a password controls who reaches a server, not
  what it does in the browser. Plotly figures and `add_html` markup render as
  given and may load external content, so sanitize untrusted input first. An
  HTML file in a preview runs in a sandboxed frame of its own origin, so its
  scripts cannot reach the Leika page, though it too may load external content.
- **Embedded Viser pages are unsandboxed** iframes, since Viser needs scripts,
  workers and storage. They send no referrer, but a same-origin target has the
  Leika page's authority, so embed only trusted Viser clients and URLs.
- **Cloudflare sees shared traffic.** TLS ends at its edge, so a shared
  dashboard's bytes exist there in the clear; use a mesh VPN if that is
  unacceptable.
- **The default `host="0.0.0.0"` serves plain HTTP** on the local network,
  where a password travels unencrypted.
- **The printed URL and password** appear in terminal scrollback and logs;
  treat them as secrets.
