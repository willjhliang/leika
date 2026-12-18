---
name: leika
description: Build live browser viewers from Python with Leika. A Leika server shows NumPy images, Matplotlib and Plotly figures, videos and Viser 3D scenes in panes beside a panel of controls (sliders, buttons, dropdowns, playback bars) whose callbacks run in Python, in every browser that opens its URL, locally or over SSH. Use when the user wants to see or interactively explore images, plots, videos or 3D scenes from a Python program in a browser, build a dashboard or debugging viewer for a running job such as a training run or simulation, add controls to one, view it from another machine, or when the user mentions Leika or code imports leika.
---

# Leika

`leika.Server()` serves a workspace to every browser that opens its URL: pages,
each with panes of content and its own control panel. Python owns the content
and controls; each browser arranges its own panes and remembers the
arrangement. Leika embeds and builds on [Viser](https://github.com/viser-project/viser).

## Install

```bash
pip install leika                    # needs Python 3.10 or newer
pip install plotly viser matplotlib  # only what your panes use
python -c "import leika; print(leika.__version__)"
```

Leika 0.4 and later require Python 3.10+. On Python 3.8 or 3.9, pip silently
installs 0.3.0, an old API this skill does not describe: run the viewer from a
Python 3.10+ environment instead. Plotly and Viser panes need their packages;
a Matplotlib pane takes any object with `savefig`. `pip install
"leika[examples]"` adds all three. Installing from GitHub (`pip install "leika
@ git+https://github.com/willjhliang/leika@COMMIT"`) builds the browser
client, so it needs Node.js 24's `npm` on `PATH`; PyPI wheels need no Node.

If a call fails, the installed version may differ from this skill: read
`help()` on the call and the
[changelog](https://willjhliang.github.io/leika/changelog.md)'s migration
notes.

## A minimal viewer

```python
import time

import numpy as np

import leika

with leika.Server(workspace_id="demo") as server:  # Prints its URL: port 8080 or the next free one.
    pane = server.panes.add_image(np.zeros((240, 320, 3)), pane_id="wave", title="Wave")
    with server.gui.add_folder("Signal"):  # Controls added in the block go in the folder.
        gain = server.gui.add_slider("Gain", 1.0, min=0.0, max=2.0, step=0.1)
        reset = server.gui.add_button("Reset")

    @reset.on_click
    def _(event: leika.GuiEvent) -> None:
        gain.value = 1.0  # Assigning updates every browser.

    x = np.linspace(0.0, 8.0, 320)
    while True:  # The server stops when the process exits or leaves this block (Ctrl+C).
        row = 0.5 + 0.25 * np.sin(x + time.time()) * gain.value  # Floats in [0, 1].
        if pane.has_viewers:  # Skip work while no browser shows this pane.
            pane.update(np.broadcast_to(row[None, :, None], (240, 320, 3)))
        time.sleep(1 / 30)
```

When only callbacks change things, end with `server.sleep_forever()` instead;
it returns on Ctrl+C. `Server()` serves from background threads and returns
at once, so a training script creates one (in one process only) and calls
`update()` from its loop.

## Panes

`server.panes` adds panes to the default page and returns a handle for each.
Every `add_*` takes `pane_id`, `title`, `visible` and `loading` (an overlay:
`True` or a message); the last three are assignable on the handle.

| Call | Shows | Update |
| --- | --- | --- |
| `add_image(array, format="auto", jpeg_quality=None, fit=None)` | RGB(A) array; `"auto"` sends RGB as JPEG, RGBA as PNG | `pane.update(array)` |
| `add_matplotlib(figure)` | the figure as SVG | change the figure, then `pane.update(figure)` |
| `add_plotly(figure, config=None)` | an interactive Plotly figure | `pane.update(figure)` |
| `add_video(source, sync_group=None, fps=None, controls=None, ...)` | a `Path` or http(s) URL, played by the browser | `pane.update(source)` |
| `add_viser(viser_server)` | a live Viser scene | change the scene through Viser |
| `add_pane()` | nothing yet | any handle's `set_image()`, `set_video()`, `set_matplotlib()`, `set_plotly()`, `set_viser()`, `clear()` |

`fit` is `"fit"`, `"fill"`, `"stretch"` or `None` (each viewer's setting).
`pane.remove()` deletes a pane. `pane.has_viewers` is true while it is visible
and some browser shows its page. `pane.invalidate_on(control)` hides stale
content as soon as a viewer changes that control, until the next update or
until the control's callbacks return, so a callback that hands work to a
thread should first set `pane.loading = "Updating…"` (or `clear()`), and the
thread publish with `loading=False`.

Each new pane splits off the right of the latest visible one. `add_row()`,
`add_column()` and `add_grid(columns=2)` return groups with the same `add_*`
methods, whose panes share space equally; `relative_to="some_pane_id"` and,
for rows and columns, `placement="bottom"` (`"left"`, `"right"`, `"top"`) set
where the group starts.

Python places panes only the first time a browser sees them; after that the
browser's saved arrangement wins, so edited layout code seems to do nothing.
Reset panes in the command palette (Ctrl+K or Cmd+K) restores Python's
placement. Arrangements are saved per server URL (port included),
`workspace_id`, `page_id` and `pane_id`: pass a fixed `port` and stable IDs,
since pages and panes added without one get a new UUID every run.

## Controls

Each page's `gui` adds controls. Each `add_*` returns a handle: read or assign
`value`, assign any other property (`slider.max = 5`), or send several at once
with `handle.update(max=5, value=3)`; every browser updates. Register
callbacks with `@handle.on_update` (inputs) or `@button.on_click`; the
`leika.GuiEvent` carries `value`, `client` and `target`.

Inputs: `add_slider(label, initial, min=, max=, step=)`, `add_multi_slider`,
`add_number`, `add_vector`, `add_text(label, initial)`, `add_checkbox(label,
initial)`, `add_dropdown(label, options)`, `add_toggle(options)`, `add_list`,
`add_color(label, (r, g, b))`, `add_button(text)` (`on_click`; a list or
tuple makes a row), `add_upload_button` (`on_upload`), `add_download_button`,
`add_preview_button`, `add_playback`. Display: `add_image`, `add_plotly`,
`add_progress_bar`, `add_html`, `add_divider`, and Markdown with
`add_text(None, "## Notes", editable=False, markdown=True)`. Containers:
`add_folder`, `add_form` (`on_submit`), `add_modal`. Also
`add_notification(title, body)`, `add_command(label, callback, hotkey="R")`
for the command palette, and `configure_theme(theme="dark")`. Every control
takes `order` and `visible`; inputs also `disabled` and `hint` (the playback
bar only `disabled`); buttons also `label`, `color="inverse"` and, on a single
button, `icon=leika.Icon.CAMERA` (a Lucide name, uppercased, hyphens as
underscores). The
[GUI reference](https://willjhliang.github.io/leika/api/gui.md) documents each.

## Pages

`server.panes` and `server.gui` belong to the default page, which
`Server(label=...)` names. `page = server.pages.add("Analysis",
page_id="analysis")` adds another, with its own `page.panes` and `page.gui`.
A page's controls show only while it is selected; modals, notifications and
`configure_theme` apply to the whole workspace. Selecting a page runs no
Python. Updates to a page a browser is not showing wait and coalesce, and
while no browser shows a page, its panes' `has_viewers` is false.

## Callbacks and threads

- Plain callbacks run in a thread pool. `async def` callbacks run on Leika's
  event loop, so they must never block (no `time.sleep`, no heavy compute).
- One browser's events are handled in order, each callback finishing before
  the next event, so keep callbacks short: hand slow work to a thread, and
  drop its result if the control's value has changed since.
- `on_update` also fires when Python assigns `value` (`event.client` is
  None), so a callback that assigns its own control can loop.
- Handles are thread-safe: update panes and controls from any thread. Wrap
  related changes in `with server.atomic():` to send them together.
- A callback's exception prints `Task failed with exception:` and a traceback
  to stderr; the server keeps running.
- `@server.on_client_connect` receives each `leika.ClientHandle`;
  `client.gui` adds controls to the default page that only that browser sees.

## Videos and playback

Videos sharing a `sync_group` play on one timeline in each browser, driven by
one panel bar (or by a member added with `controls=True`):

```python
from pathlib import Path

import leika

server = leika.Server(workspace_id="episode")
bar = server.gui.add_playback(sync_group="episode")
row = server.panes.add_row()
for name in ("left", "right"):
    row.add_video(Path(f"{name}.mp4"), pane_id=name, title=name, sync_group="episode", fps=30)


@bar.on_update  # Browsers report their playback while a callback is registered.
def follow(event: leika.PlaybackEvent) -> None:
    if event.changed:  # A play, pause, seek or other change, not just the next frame.
        print(event.client_id, round(event.time * 30))  # The frame that browser shows.


server.sleep_forever()
```

Each browser owns a group's clock, so on its bar assigning `time` or `playing`,
or calling `advance()`, raises `ValueError`. Give members a shared time origin
and the same `fps`. Leika reads each local `Path` into memory when added (at
most 64 MiB, else `ValueError`), into a shared 128 MiB cache that evicts the
oldest, whose videos then fail to load; serve larger or many videos elsewhere
and pass URLs. For content Python renders,
pass `duration` instead of `sync_group` (exactly one of the two) and publish
the clock as you go:

```python
import time

import leika

server = leika.Server()
playback = server.gui.add_playback(duration=10.0, fps=30)
position = server.gui.add_text("Time", "0.00 s", editable=False)
previous = time.monotonic()
while True:
    now = time.monotonic()
    t = playback.advance(now - previous)  # Honors pause, speed and loop; returns the time.
    previous = now
    position.value = f"{t:.2f} s"  # Render the frame at time t here.
    time.sleep(1 / 30)
```

This bar's `on_update` runs after each viewer command (play, seek, ...),
never for your own assignments or `advance()`.

## Viser scenes

```python
import viser

import leika

viser_server = viser.ViserServer(host="127.0.0.1", port=8081)  # Loopback, and a fixed port, not 0.
viser_server.scene.add_frame("/origin")
server = leika.Server()
server.panes.add_viser(viser_server, pane_id="scene", title="Scene")
server.sleep_forever()
```

Leika proxies the scene through its own port and password, so only Leika's
port needs forwarding. Build controls with `server.gui` and change the scene in
their callbacks. You own the Viser server: stop it with `viser_server.stop()`.

## Remote access

- The server binds `0.0.0.0` although it prints `localhost`. From another
  machine, forward the port it printed (`ssh -L 8080:localhost:8080
  user@host`) and open `http://localhost:8080`.
- A browser using any other host name (machine, DNS, mDNS or Tailscale name)
  gets `403 FORBIDDEN` until it is allowed: `Server(allowed_hosts=["gpu-box",
  "gpu-box.example.ts.net"])`, or, for servers that pass no `allowed_hosts`, a
  JSON list in `~/.config/leika/allowed_hosts.json` (under `$XDG_CONFIG_HOME`
  if set).
- `Server(password="...")` guards every request; scripts send it in an
  `x-leika-password` header. `Server(host="127.0.0.1")` keeps it local.
- `Server(host="127.0.0.1", share=True)` prints a public Cloudflare URL and,
  unless you pass one, a generated password; it needs `cloudflared` on `PATH`.
- In Jupyter: `Server(allow_embedding=True)`, then `server.show()`.

## Performance

- Updates to a slow browser coalesce to the newest and go out at most 60 times
  a second, so a slow browser never backs up your program; each `update()`
  still encodes in your thread, so publish at the rate you need and skip
  computing frames while `pane.has_viewers` is false (still publish what a
  viewer asked for).
- RGB images default to JPEG at quality 85; use `format="png"` for exact
  pixels, such as masks, and downsample large frames.
- A Matplotlib pane re-renders the whole SVG on every update. Use
  `matplotlib.figure.Figure`, not `pyplot`, in servers and threads, and keep
  your own reference (Leika holds a weak one). Make it readable in both themes
  with transparent faces and mid-gray ink: `Figure(facecolor="none")`,
  `fig.add_subplot(facecolor="none")`, `ax.tick_params(colors="gray")`, and
  gray spines, labels and title. For many points use Plotly (`go.Scattergl`)
  or an image.
- A Plotly pane keeps a JSON snapshot: call `update(figure)` after changes.

## Pitfalls

- Images are NumPy `(height, width, 3 or 4)`. Floats are read as 0 to 1 and
  integers as 0 to 255, clipped silently: divide 0-255 floats by 255, rescale
  depth or `uint16` yourself, and cast boolean masks
  (`mask.astype(np.uint8) * 255`), which raise. Convert grayscale with
  `np.repeat(gray[..., None], 3, axis=2)` and a CHW tensor with
  `t.detach().float().permute(1, 2, 0).cpu().numpy()`. NaN and infinite
  values raise.
- `add_toggle` takes a sequence of options; use `add_checkbox` for one boolean.
- Removed handles refuse updates (`RuntimeError`). Assigning an attribute a
  Leika object doesn't have, or a read-only one such as `server.port`, raises
  `AttributeError`, and `update()` with an unknown keyword raises `TypeError`.
- `add_html`, Plotly figures and previewed HTML render as given: never pass
  untrusted input.
- If the server logs `Connection rejected. Protocol mismatch`, the open page
  and the Python process run different Leika versions: restart the program
  and reload the page.

## Check that a viewer works

1. Start it in the background, unbuffered, and keep its PID:
   `python -u app.py > leika.log 2>&1 & echo $! > leika.pid`. Wait for
   `Leika listening at` in `leika.log` and take the URL from it,
   `URL=$(sed -n 's/^Leika listening at //p' leika.log | head -1)`: the port
   moves past 8080 when 8080 is taken, and whatever answers there may be
   another program.
2. `curl -s -o /dev/null -w "%{http_code}\n" "$URL/"` prints 200; 401 means
   it needs the password (`-H "x-leika-password: ..."`), and 403 that the
   host name is not allowed.
3. To see it, with Playwright and its browser installed (`pip install
   playwright && python -m playwright install chromium`), run
   `python -m playwright screenshot --wait-for-timeout 3000 --viewport-size "1440, 900" "$URL/" shot.png`
   and view `shot.png`; the log shows `(leika) Connection opened`. Behind a
   password this captures the login page: use Playwright's Python API with
   `browser.new_context(extra_http_headers={"x-leika-password": "..."})`.
4. After interacting, check the log for `Task failed with exception`, then
   `kill $(cat leika.pid)`.

## Look things up

- [llms.txt](https://willjhliang.github.io/leika/llms.txt) indexes the docs;
  [llms-full.txt](https://willjhliang.github.io/leika/llms-full.txt) is all of
  them in one file. Every page is also Markdown at its URL with `.md`:
  [panes.md](https://willjhliang.github.io/leika/panes.md) (pages, panes,
  layout, playback), [api/gui.md](https://willjhliang.github.io/leika/api/gui.md)
  (controls), [remote-access.md](https://willjhliang.github.io/leika/remote-access.md).
- API entries are anchored at dotted paths, such as
  [api/gui.md#leika.GuiApi.add_slider](https://willjhliang.github.io/leika/api/gui.md#leika.GuiApi.add_slider)
  or [api/panes.md#leika.Panes.add_image](https://willjhliang.github.io/leika/api/panes.md#leika.Panes.add_image);
  in the Markdown, an entry's heading ends in `{#leika.GuiApi.add_slider}`.
- Offline, `help(leika.Panes.add_video)` and the like show the installed
  version's docstrings; the repository has runnable
  [examples](https://github.com/willjhliang/leika/tree/main/examples).
