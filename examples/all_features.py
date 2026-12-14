"""Every Leika pane type, control and feature, across four pages.

A development tool for checking changes by hand and debugging, not a user
example. **Live signals** renders a NumPy field and a Plotly chart from a timeline that
Python owns, with every kind of control around them. **Analysis** draws the
chart's histogram with Matplotlib, plays three camera clips, two of them on one
video timeline whose bar sits in the panel or a pane, and has a pane that
switches between every kind of content.
**3D scene** steers a Viser point cloud. **Stress** feeds Leika worst-case data
for a viewer to poke at: long, unbroken, right-to-left and emoji text, extreme
numbers, 10,000 options, hundreds of rows, many panes, a control updated 60
times a second, a burst of notifications, a slow callback and a long modal.

Install the optional dependencies, with Viser 1.1 or newer, and run from the
repository root::

    python -m pip install -e ".[examples]"
    python examples/all_features.py
"""

from __future__ import annotations

import io
import threading
import time
from collections.abc import Callable
from contextlib import ExitStack
from itertools import count
from pathlib import Path
from typing import Any

import numpy as np
import plotly.graph_objects as go
import plotly.io as pio
import viser
from matplotlib.figure import Figure
from PIL import Image

import leika

ASSETS = Path(__file__).resolve().parent / "assets" / "allegro"
CLIPS: tuple[str, ...] = ("front_left", "front_right", "overhead")
FPS = 30  # The clips' frame rate.
NOTES_MD = """\
# All features

The controls drive a NumPy field and a Plotly chart on this page, a histogram
and a pane of any content on **Analysis**, and a point cloud on **3D scene**.
**Stress** holds worst-case data.

| Button | What it does |
| --- | --- |
| Download signal CSV | Saves the chart's samples as a file |
| Preview signal report | Shows them here, as a web page |
| Preview signal PDF | Draws them with Matplotlib, as a PDF |
"""

HEIGHT, WIDTH = 300, 480
Y, X = np.mgrid[-1.0 : 1.0 : complex(HEIGHT), -1.5 : 1.5 : complex(WIDTH)]
PALETTES: dict[str, Callable[[np.ndarray], tuple[np.ndarray, ...]]] = {
    "Ocean": lambda v: (20 + 70 * v, 40 + 190 * v, 100 + 155 * v),
    "Magma": lambda v: (255 * np.sqrt(v), 165 * v**2, 70 + 150 * (1 - v)),
    "Viridis": lambda v: (50 + 180 * v, 35 + 215 * np.sin(v * np.pi / 2), 120 + 120 * (1 - v)),
}
TINT = (20, 90, 210, 45)
RATE = 2.2  # Radians of phase per second of the timeline.
# Leika sends a Matplotlib figure as drawn, so it uses colors that read in
# both the light and the dark theme.
FIGURE_INK = "#8a8a8a"
FIGURE_FILL = "#6aa9d8"
CLOUD_SHAPES = ("Gaussian", "Shell", "Spiral")
VIEWS = {"Front": (0.0, -3.2, 0.8), "Top": (0.0, -0.01, 3.4), "Side": (3.2, 0.0, 0.8)}
LAYOUTS: dict[str, Any] = {"Left": "left", "Right": "right", "Floating": "floating"}
THEMES: dict[str, Any] = {"Viewer's choice": None, "Auto": "auto", "Light": "light", "Dark": "dark"}
FITS: dict[str, Any] = {
    "Viewer's setting": None,
    "Fit": "fit",
    "Fill": "fill",
    "Stretch": "stretch",
}

# Worst-case values for the Stress page, each one a real user could produce.
LONG_NAME = "Aleksandra Wiśniewska-Kowalczyk"
LONG_TITLE = "Senior Product Design Engineer, Platform Infrastructure, on call for the sweep"
LONG_PATH = (
    "/data/recordings/tabletop/pick-and-place/2026-01-01T09-41-07.384Z/"
    "episode_000127/front_left_camera_rgb_exposure_bracketed.mp4"
)
LONG_URL = "https://example.com/workspaces/acme/projects/q3-launch/docs/9f8e7d6c5b4a?tab=comments&filter=unresolved"
LONG_EMAIL = "bartholomew.fitzgerald@northwind-industries-holdings.example.com"
LONG_FILENAME = "Q3 Board Deck — FINAL (revised) v12 [approved by legal].pdf"
SCRIPTS = {
    "Arabic": "نور الهدى عبد الرحمن",
    "Hebrew": "שלום עולם, ברוכים הבאים",
    "Chinese": "王秀英的第三次实验",
    "Vietnamese": "Đặng Thị Ngọc Hân",
    "Emoji": "👩🏽‍💻 Priya 🦊 🇯🇵",
    "German": "Benachrichtigungseinstellungen",
}


def render_field(
    time_s: float,
    frequency: float,
    palette: str,
    offset: tuple[float, float],
    tint: tuple[int, int, int, int],
) -> np.ndarray:
    """Render a colorful RGB field without another plotting dependency."""
    phase = RATE * time_s
    x, y = X + offset[0], Y + offset[1]
    value = 0.5 + 0.5 * np.tanh(
        np.sin(frequency * x * 3.0 + phase)
        + np.cos(frequency * y * 4.0 - phase * 0.7)
        + 0.5 * np.sin((x + y) * 5.0 + phase * 1.4)
    )
    alpha = 0.35 * tint[3] / 255.0
    frame = np.stack(PALETTES[palette](value), axis=-1) * (1.0 - alpha)
    return np.clip(frame + np.asarray(tint[:3]) * alpha, 0.0, 255.0).astype(np.uint8)


def signal_window(time_s: float, trail: float) -> tuple[np.ndarray, np.ndarray]:
    """The chart's samples: the signal over the trailing part of the timeline."""
    times = np.linspace(max(0.0, time_s - 10.0 * trail), time_s, 240)
    return times, np.sin(RATE * times) * np.cos(0.37 * times)


def signal_page(times: np.ndarray, values: np.ndarray) -> bytes:
    """The chart's samples as a self-contained web page: a line and a summary."""
    x = 480 * (times - times[0]) / max(times[-1] - times[0], 1e-9)
    points = " ".join(f"{a:.1f},{60 - 50 * b:.1f}" for a, b in zip(x, values))
    summary = "".join(
        f"<tr><th>{name}</th><td>{value:.4f}</td></tr>"
        for name, value in (("Mean", values.mean()), ("Min", values.min()), ("Max", values.max()))
    )
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><title>Signal report</title>
<style>
  body {{ font: 15px system-ui, sans-serif; margin: 2rem; }}
  svg {{ max-width: 100%; height: auto; }}
  th {{ text-align: left; }}
</style>
<h1>Signal report</h1>
<p>{len(values)} samples from t = {times[0]:.1f} s to {times[-1]:.1f} s.</p>
<svg viewBox="0 0 480 120" width="480"><polyline points="{points}" fill="none"
  stroke="#1f6feb" stroke-width="2"/></svg>
<table>{summary}</table>
""".encode()


def signal_pdf(times: np.ndarray, values: np.ndarray) -> bytes:
    """The chart's samples drawn with Matplotlib, as a PDF."""
    figure = Figure(figsize=(6, 3), layout="constrained")
    axes = figure.add_subplot(xlabel="time (s)", ylabel="signal")
    axes.plot(times, values)
    buffer = io.BytesIO()
    figure.savefig(buffer, format="pdf")
    return buffer.getvalue()


def ramp(height: int, width: int, channels: int = 3) -> np.ndarray:
    """A diagonal color ramp of any shape, standing in for a camera frame;
    with four channels it fades out to the right."""
    y, x = np.mgrid[0.0 : 1.0 : complex(height), 0.0 : 1.0 : complex(width)]
    layers = [40 + 200 * x, 60 + 150 * y, 220 - 160 * x * y, 255 * (1 - x)][:channels]
    return np.stack(layers, axis=-1).astype(np.uint8)


def cloud_points(shape: str, count: int) -> np.ndarray:
    """Points for the Viser scene, which Leika's controls choose."""
    rng = np.random.default_rng(0)
    if shape == "Shell":
        directions = rng.normal(size=(count, 3))
        directions /= np.linalg.norm(directions, axis=1, keepdims=True)
        return (directions * rng.uniform(0.9, 1.0, (count, 1))).astype(np.float32)
    if shape == "Spiral":
        t = np.linspace(0.0, 6.0 * np.pi, count)
        radius = np.linspace(0.15, 1.2, count)
        return np.stack(
            [radius * np.cos(t), radius * np.sin(t), np.linspace(-1.0, 1.0, count)], axis=-1
        ).astype(np.float32)
    return rng.normal(scale=0.5, size=(count, 3)).astype(np.float32)


def style_axes(figure: Figure, xlabel: str, ylabel: str) -> Any:
    """The figure's one set of axes, cleared and inked for either theme."""
    axes = figure.axes[0] if figure.axes else figure.add_subplot()
    axes.clear()
    axes.set_facecolor("none")
    for side in ("top", "right"):
        axes.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        axes.spines[side].set_color(FIGURE_INK)
    axes.tick_params(colors=FIGURE_INK, labelsize=9)
    axes.set_xlabel(xlabel, color=FIGURE_INK, fontsize=9)
    axes.set_ylabel(ylabel, color=FIGURE_INK, fontsize=9)
    return axes


def draw_histogram(figure: Figure, values: np.ndarray) -> None:
    """Redraw the histogram of the chart's samples in place."""
    axes = style_axes(figure, "signal", "count")
    axes.hist(values, bins=24, range=(-1.0, 1.0), color=FIGURE_FILL, edgecolor="none")
    axes.axvline(float(np.mean(values)), color=FIGURE_INK, linewidth=1.0, linestyle="--")


def sweep_report(runs: int) -> str:
    """A long Markdown report with a wide table and a long code line."""
    columns = ("run", "seed", "learning rate", "batch", "dropout", "epochs", "restarts", "owner")
    rows = [
        f"| {run:04d} | {2**31 - run} | {3e-4 / run:.3e} | {64 * run} | {0.01 * run:.2f} "
        f"| {run % 23} | {run % 7} | {LONG_NAME if run % 2 else LONG_EMAIL} |"
        for run in range(1, runs + 1)
    ]
    sections = [
        f"## Run {run}\n\n{LONG_TITLE}. The sweep wrote its frames to `{LONG_PATH}`."
        for run in range(1, runs + 1)
    ]
    return "\n\n".join(
        [
            "# Overnight sweep report",
            f"Owner: {LONG_NAME} ({LONG_EMAIL}). Dashboard: <{LONG_URL}>.",
            "| " + " | ".join(columns) + " |\n|" + " --- |" * len(columns) + "\n" + "\n".join(rows),
            "```bash\npython train.py "
            + " ".join(f"--{name.replace(' ', '-')}={index}" for index, name in enumerate(columns))
            + f" --output={LONG_PATH}\n```",
            *sections,
        ]
    )


def build_signals(
    server: leika.Server,
) -> tuple[leika.GuiPlaybackHandle, leika.GuiSliderHandle[float], Callable[[int, float], None]]:
    """The default page: a field and a chart, driven by every kind of control.

    Returns the timeline, the trail slider, and the function that renders a
    frame at a time on the timeline."""
    gui = server.gui

    # The field and the chart side by side, and a pane that appears once
    # someone uploads an image.
    grid = server.panes.add_grid(columns=2)
    field_pane = grid.add_image(
        render_field(0.0, 1.2, "Ocean", (0.0, 0.0), TINT),
        pane_id="field",
        title="Live NumPy field",
        fit="fill",
        format="jpeg",
        jpeg_quality=82,
    )
    plot_figure = go.Figure(go.Scatter(x=[0.0], y=[0.0], mode="lines", fill="tozeroy"))
    plot_figure.update_layout(showlegend=False, uirevision="signal")
    plot_pane = grid.add_plotly(
        plot_figure, pane_id="signal", title="Interactive Plotly", config={"displayModeBar": False}
    )
    upload_pane = grid.add_pane(pane_id="upload", title="Uploaded image", visible=False)

    with gui.add_folder("Playback and signal"):
        timeline = gui.add_playback(duration=60, playing=True, fps=30)
        last_command = gui.add_text("Last command", "None yet", editable=False)
        trail = gui.add_slider(
            "Trail",
            0.6,
            min=0.05,
            max=1.0,
            step=0.01,
            marks=((0.05, "short"), (1.0, "long")),
            show_value=True,
            hint="Fast drags stay optimistic while Python catches up.",
        )
        frequency = gui.add_number("Frequency", 1.2, min=0.2, max=3.0, step=0.05)
        plot_range = gui.add_multi_slider(
            "Plot range", (-1.5, 1.5), min=-3.0, max=3.0, step=0.1, min_range=0.5
        )
        reset = gui.add_button("Reset timeline", icon=leika.Icon.REFRESH_CW, color="inverse")
        locked = gui.add_checkbox("Lock", False, hint="Disables the rows above.")
        buffering = gui.add_checkbox(
            "Buffering", False, hint="Holds the timeline, as while Python prepares frames."
        )

    with gui.add_folder("Image appearance"):
        palette = gui.add_toggle(tuple(PALETTES), label="Palette")
        nudge = gui.add_button(("Left", "Right"), label="Nudge")
        with gui.add_folder("Color adjustments"):
            offset = gui.add_vector("Offset", (0.0, 0.0), step=0.05)
            tint = gui.add_color("Tint", TINT)
            plot_color = gui.add_color("Plot line", (196, 196, 196))
            revert = gui.add_button("Revert", label="Colors")
        gui_preview = gui.add_image(field_pane.image[::4, ::4], label="Preview", format="jpeg")
        show_field = gui.add_checkbox("Show field", True, hint="Hides or shows the field's pane.")
        field_title = gui.add_text("Field title", field_pane.title)

    with gui.add_folder("Charts"):
        plotly_theme = gui.add_dropdown(
            "Plotly theme",
            tuple(pio.templates),
            initial_value="plotly",
            searchable=True,
            hint="Type to filter. The plotly template follows the viewer's theme.",
        )
        plot_overlays = gui.add_toggle(
            ("Grid", "Zero line"), label="Overlays", multiple=True, initial_value="Grid"
        )
        gui_plot = gui.add_plotly(
            plot_figure, aspect=2.0, config={"displayModeBar": False, "staticPlot": True}
        )

    with gui.add_folder("Actions"):
        panel_actions = gui.add_button(("Notify", "Open modal"), color=("default", "inverse"))
        upload = gui.add_upload_button("Show an image", mime_type="image/*", icon=leika.Icon.UPLOAD)
        with gui.add_folder("Popup example", popup=True):
            gui.add_html(
                "<p>A popup folder keeps its controls behind <b>one row</b>.</p>"
                f'<img src="{server.register_http_asset(ASSETS / "cube.png")}" alt="" width="64">'
            )
            guides = gui.add_checkbox("Show guides", True, hint="Shows or hides the group below.")
            with gui.add_folder("Nested group", expand_by_default=False) as nested:
                gui.add_slider("Guide opacity", 0.7, min=0.0, max=1.0, step=0.05)
        gui.add_divider()

        def signal_csv(_: object) -> bytes:
            times, values = signal_window(timeline.state.time, trail.value)
            rows = "".join(f"{t:.3f},{v:.4f}\n" for t, v in zip(times, values))
            return ("time,signal\n" + rows).encode()

        gui.add_download_button(
            "Download signal CSV", signal_csv, filename="signal.csv", icon=leika.Icon.DOWNLOAD
        )
        gui.add_download_button(
            "Download the cube texture", ASSETS / "cube.png", icon=leika.Icon.DOWNLOAD
        )
        gui.add_preview_button(
            "Preview signal report",
            lambda _: signal_page(*signal_window(timeline.state.time, trail.value)),
            filename="signal.html",
            icon=leika.Icon.EYE,
        )
        gui.add_preview_button(
            "Preview signal PDF",
            lambda _: signal_pdf(*signal_window(timeline.state.time, trail.value)),
            filename="signal.pdf",
            icon=leika.Icon.FILE_CHART_LINE,
        )
        gui.add_preview_button(
            "Read the notes", NOTES_MD.encode(), filename="notes.md", icon=leika.Icon.BOOK_OPEN
        )
        gui.add_divider()

        with gui.add_form(label="Annotation") as annotation:
            note_title = gui.add_text("Title", "Interesting spike")
            note_body = gui.add_text("Note", "", multiline=True)
            note_level = gui.add_toggle(("Info", "Warning"), label="Level")
        log = gui.add_text(
            None, "_Nothing logged yet._", editable=False, markdown=True, multiline=True
        )
        with gui.add_form(mini=True) as broadcast:
            message = gui.add_text("Broadcast", "")
        gui.add_text(
            None,
            "![The cube's texture](cube.png) Markdown images resolve from `image_root`.",
            editable=False,
            markdown=True,
            image_root=ASSETS,
        )
        gui.add_text(
            "Scratch", "One line\nper idea\nscrolls past\nthree rows", multiline=True, rows=3
        )
        gui.add_list(
            "Watch for", ("phase drift", "edge ringing"), hint="Drag an entry to reorder it."
        )
        todo = gui.add_list(
            "To do",
            (("Sweep the offset", True), "Log the ringing", "Export the run"),
            mark="check",
            hint="Drag an entry to reorder it; its tick goes with it.",
        )
        preflight = gui.add_list(
            "Before a run",
            ("Warm up the source", ("Zero the offset", True), "Clear the log"),
            mark="check",
            frozen=True,
        )
        progress = gui.add_progress_bar(0.0)
        gui.add_list(
            "Density",
            ("Compact", ("Comfortable", True), "Spacious"),
            mark="radio",
            hint="Choose one density or edit and reorder the choices.",
        )
        gui.add_list("Quality", (("Draft", True), "Balanced", "Maximum"), mark="radio", frozen=True)
        gui.add_progress_bar(40.0, animated=True)

    # Callbacks run on worker threads while the main loop updates the chart's
    # data, so one lock keeps each change and publication of the figure whole.
    plot_lock = threading.Lock()

    def publish_plot() -> None:
        with server.atomic():
            plot_pane.update(plot_figure)
            gui_plot.figure = plot_figure

    def restyle_plot(_: object = None) -> None:
        red, green, blue = plot_color.value
        grid_on, zero_on = "Grid" in plot_overlays.value, "Zero line" in plot_overlays.value
        with plot_lock:
            plot_figure.update_layout(template=plotly_theme.value)
            plot_figure.update_xaxes(showgrid=grid_on, zeroline=zero_on)
            plot_figure.update_yaxes(showgrid=grid_on, zeroline=zero_on)
            plot_figure.update_traces(
                line={"color": f"rgb({red},{green},{blue})", "width": 3},
                fillcolor=f"rgba({red},{green},{blue},0.12)",
            )
            publish_plot()

    for control in (plotly_theme, plot_overlays, plot_color):
        control.on_update(restyle_plot)
    restyle_plot()

    @timeline.on_update
    def _(event: leika.PlaybackEvent) -> None:
        detail = "" if event.value is None else f" {event.value:g}"
        last_command.value = f"{event.action}{detail} at {event.state.time:.1f} s"

    @reset.on_click
    def _(_) -> None:
        timeline.update(time=0.0, playing=True)
        gui.add_notification("Timeline reset", "Back to 0 s.", auto_close_seconds=2.0)

    @locked.on_update
    def _(_) -> None:
        for control in (trail, frequency, plot_range, reset):
            control.disabled = locked.value

    @buffering.on_update
    def _(_) -> None:
        timeline.buffering = buffering.value

    @guides.on_update
    def _(_) -> None:
        nested.visible = guides.value

    @revert.on_click
    def _(_) -> None:
        offset.value = (0.0, 0.0)
        tint.value = TINT
        plot_color.value = (196, 196, 196)

    @nudge.on_click
    def _(event: leika.GuiEvent[Any]) -> None:
        x, y = offset.value
        offset.value = (round(x + (0.1 if event.target.value == "Right" else -0.1), 2), y)

    @show_field.on_update
    def _(_) -> None:
        field_pane.visible = show_field.value

    @field_title.on_update
    def _(_) -> None:
        field_pane.title = field_title.value

    @panel_actions.on_click
    def _(event: leika.GuiEvent[Any]) -> None:
        if event.target.value == "Notify":
            gui.add_notification(
                "Leika is live",
                f"{len(server.clients)} browser client(s) connected.",
                auto_close_seconds=2.5,
            )
            return
        with gui.add_modal("Python-created modal") as modal:
            gui.add_text(
                None, "Built with the same GUI API as the panel.", editable=False, markdown=True
            )
            gui.add_slider("Local control", 0.65, min=0.0, max=1.0, step=0.01)
            gui.add_button("Close").on_click(lambda _: modal.close())

    @upload.on_upload
    def _(event: leika.GuiEvent[Any]) -> None:
        uploaded = event.value
        try:
            image = np.asarray(Image.open(io.BytesIO(uploaded.content)).convert("RGB"))
        except OSError:
            gui.add_notification("Not an image", uploaded.name, auto_close_seconds=3.0)
            return
        upload_pane.set_image(image)
        upload_pane.title = uploaded.name
        upload_pane.visible = True

    entries: list[str] = []

    @annotation.on_submit
    def _(_) -> None:
        title = note_title.value.strip() or "Untitled"
        body = f" -- {note_body.value.strip()}" if note_body.value.strip() else ""
        entries.insert(
            0, f"- `t={timeline.state.time:5.1f}s` **{title}** ({note_level.value[0]}){body}"
        )
        del entries[3:]
        log.value = "\n".join(entries)
        annotation.reset_form()
        gui.add_notification("Annotation logged", title, auto_close_seconds=2.0)

    @broadcast.on_submit
    def _(_) -> None:
        if message.value.strip():
            gui.add_notification("Broadcast", message.value, auto_close_seconds=3.0)
            message.value = ""

    def show_progress(_: object = None) -> None:
        done = len(todo.marked) + len(preflight.marked)
        progress.value = 100.0 * done / max(1, len(todo.value) + len(preflight.value))

    todo.on_update(show_progress)
    preflight.on_update(show_progress)
    show_progress()

    play_command = gui.add_command(
        "Pause the timeline",
        description="Pause or resume the field",
        hotkey="P",
        icon=leika.Icon.PAUSE,
    )

    @play_command.on_trigger
    def _(_) -> None:
        timeline.playing = not timeline.playing
        play_command.label = "Pause the timeline" if timeline.playing else "Resume the timeline"

    gui.add_command("Log the annotation", annotation.submit_form, hotkey="L", modifier="alt")
    download_command = gui.add_command(
        "Download signal CSV", hotkey="D", modifier="shift", icon=leika.Icon.DOWNLOAD
    )

    @download_command.on_trigger
    def _(event: leika.CommandEvent) -> None:
        event.client.send_file_download("signal.csv", signal_csv(event), save_immediately=True)

    notes_command = gui.add_command("Show me the notes", icon=leika.Icon.BOOK_OPEN)

    @notes_command.on_trigger
    def _(event: leika.CommandEvent) -> None:
        event.client.send_file_preview("notes.md", NOTES_MD.encode())

    gui.add_command("Export to the cloud", description="Not set up on this server", disabled=True)

    published = None

    def render(frame: int, now: float) -> None:
        nonlocal published
        # Publish at most every other frame, only when something changed and
        # only while someone shows the page.
        state = (
            now,
            frequency.value,
            palette.value,
            offset.value,
            tint.value,
            trail.value,
            plot_range.value,
        )
        if frame % 2 or state == published or not (field_pane.has_viewers or plot_pane.has_viewers):
            return
        published = state
        image = render_field(now, frequency.value, palette.value[0], offset.value, tint.value)
        times, values = signal_window(now, trail.value)
        with plot_lock:
            plot_figure.data[0].update(x=times, y=values)
            plot_figure.update_yaxes(range=list(plot_range.value))
            with server.atomic():
                field_pane.update(image)
                gui_preview.image = image[::4, ::4]
                publish_plot()

    return timeline, trail, render


def build_workspace(server: leika.Server) -> None:
    """Workspace-wide settings, sends to every browser or one, and each
    browser's own controls, in a folder on the default page."""
    gui = server.gui
    with gui.add_folder("Workspace", expand_by_default=False):
        viewers = gui.add_text("Viewers", "No browsers", editable=False)
        layout = gui.add_toggle(tuple(LAYOUTS), label="Panel")
        theme = gui.add_dropdown(
            "Theme", tuple(THEMES), hint="Sets every viewer's theme, except Viewer's choice."
        )
        with gui.add_form(mini=True) as rename:
            page_name = gui.add_text("Page name", server.pages.default.name)
        send = gui.add_button(("Notes", "Texture link"), label="Send all")

    def configure(_: object = None) -> None:
        gui.configure_theme(control_layout=LAYOUTS[layout.value[0]], theme=THEMES[theme.value])

    layout.on_update(configure)
    theme.on_update(configure)
    configure()

    @rename.on_submit
    def _(_) -> None:
        try:
            server.pages.default.name = page_name.value
        except ValueError as error:
            gui.add_notification("Cannot rename the page", str(error), auto_close_seconds=4.0)
            page_name.value = server.pages.default.name

    @send.on_click
    def _(event: leika.GuiEvent[Any]) -> None:
        if event.target.value == "Notes":
            server.send_file_preview("notes.md", NOTES_MD.encode())
        else:
            server.send_file_download("cube.png", ASSETS / "cube.png")

    def count_viewers(_: leika.ClientHandle) -> None:
        total = len(server.clients)
        viewers.value = f"{total} browser{'' if total == 1 else 's'}"

    # Async callbacks run on Leika's event loop rather than a worker thread.
    @server.on_client_connect
    async def _(client: leika.ClientHandle) -> None:
        count_viewers(client)
        client.gui.add_text(
            "This browser",
            f"Client {client.client_id}",
            editable=False,
            order=0,
            hint="Only this browser sees this row.",
        )
        client.gui.add_command(
            "Remove this browser's own rows", client.gui.reset, icon=leika.Icon.TRASH_2
        )
        client.gui.add_notification(
            "Welcome to Leika",
            "Drag pane titles, resize dividers, or press Ctrl/Cmd+K.",
            auto_close_seconds=4.0,
        )

    server.on_client_disconnect(count_viewers)


def build_analysis(
    page: leika.Page,
    viser_server: viser.ViserServer,
    timeline: leika.GuiPlaybackHandle,
    trail: leika.GuiSliderHandle[float],
    stopping: threading.Event,
) -> None:
    """The chart's histogram, camera clips, and a pane of any content."""
    # The figure is large against its type because the pane scales the SVG.
    histogram = Figure(figsize=(7.5, 4.6), layout="constrained", facecolor="none")
    draw_histogram(histogram, signal_window(0.0, 0.6)[1])
    histogram_pane = page.panes.add_matplotlib(
        histogram, pane_id="distribution", title="Matplotlib histogram"
    )
    any_pane = page.panes.add_pane(pane_id="any", title="Any content")
    cameras = page.panes.add_row(relative_to="distribution", placement="bottom")
    synced = [
        cameras.add_video(
            ASSETS / f"{name}.mp4",
            pane_id=name,
            title=name.replace("_", " "),
            sync_group="cameras",
            fps=FPS,
        )
        for name in CLIPS[:2]
    ]
    third = cameras.add_video(
        ASSETS / "overhead.mp4", pane_id="third", title="Third clip", sync_group="third", fps=FPS
    )

    gui = page.gui
    with gui.add_folder("Cameras"):
        camera_controls = gui.add_video_controls(sync_group="cameras")
        bar_place = gui.add_toggle(
            ("Panel", "Pane"), label="Bar in", hint="Where the cameras' playback bar sits."
        )
        frame = gui.add_text(None, "Waiting for the clips…", editable=False, markdown=True)
        show_cameras = gui.add_checkbox("Show panes", True)
        fit = gui.add_dropdown("Fit", tuple(FITS), hint="How every clip fills its pane.")
    with gui.add_folder("Third clip"):
        gui.add_video_controls("Own timeline", sync_group="third")
        clip = gui.add_dropdown(
            "Clip", CLIPS, initial_value="overhead", hint="Lists the clips on disk as it opens."
        )
        join = gui.add_checkbox("Join cameras", False, hint="Plays on the cameras' timeline.")
        clip_title = gui.add_text("Title", third.title)
    with gui.add_folder("Any content"):
        content = gui.add_dropdown(
            "Show",
            ("Nothing", "Image", "Video", "Matplotlib", "Plotly", "Viser"),
            initial_value="Image",
        )

    @camera_controls.on_timeline
    def _(event: leika.VideoTimelineEvent) -> None:
        state = "playing" if event.playing else "paused"
        frame.value = (
            f"Frame **{round(event.time * FPS)}** of {round(event.duration * FPS)}, "
            f"{state} at {event.rate:g}×"
        )

    # The group's bar sits in the panel or over its first pane; hidden, the
    # panel's controls still report the timeline.
    @bar_place.on_update
    def _(_) -> None:
        in_pane = bar_place.value == ("Pane",)
        camera_controls.visible = not in_pane
        synced[0].controls = in_pane

    @show_cameras.on_update
    def _(_) -> None:
        for pane in synced:
            pane.visible = show_cameras.value

    @fit.on_update
    def _(_) -> None:
        for pane in (*synced, third):
            pane.fit = FITS[fit.value]

    @clip.on_open
    def _(_) -> None:
        clip.options = sorted(path.stem for path in ASSETS.glob("*.mp4"))

    @clip.on_update
    def _(_) -> None:
        third.update(ASSETS / f"{clip.value}.mp4")

    @join.on_update
    def _(_) -> None:
        third.sync_group = "cameras" if join.value else "third"

    @clip_title.on_update
    def _(_) -> None:
        third.title = clip_title.value

    # The pane hides stale content the moment the choice changes, and shows
    # content again once a publication answers the latest choice.
    any_pane.invalidate_on(content)
    sketch = Figure(figsize=(5.0, 3.6), layout="constrained", facecolor="none")
    style_axes(sketch, "time (s)", "signal").plot(*signal_window(20.0, 1.0), color=FIGURE_FILL)
    bars = go.Figure(go.Bar(x=list(PALETTES), y=[3, 5, 2]))

    def show(kind: str) -> None:
        """Fill the pane with one kind of content, or empty it."""
        any_pane.title = f"Any content: {kind}"
        if kind == "Image":
            any_pane.set_image(ramp(240, 320, 4), fit="fit", loading=False)
        elif kind == "Video":
            # Outside a sync group, a video has its own playback bar.
            any_pane.set_video(ASSETS / "front_right.mp4", fps=FPS, loading=False)
        elif kind == "Matplotlib":
            any_pane.set_matplotlib(sketch, loading=False)
        elif kind == "Plotly":
            any_pane.set_plotly(bars, config={"displayModeBar": False}, loading=False)
        elif kind == "Viser":
            any_pane.set_viser(viser_server, loading=False)
        else:
            any_pane.clear(loading=False)

    show(content.value)

    @content.on_update
    def _(_) -> None:
        kind = content.value
        if kind != "Nothing":
            any_pane.clear(loading=f"Preparing the {kind}…")
            time.sleep(0.5)  # Stands in for slow work.
        if content.value == kind:  # Unless a newer choice took over.
            show(kind)

    next_clip = gui.add_command(
        "Next clip", hotkey="N", description="A hotkey that works only on this page"
    )

    @next_clip.on_trigger
    def _(_) -> None:
        clip.value = CLIPS[(CLIPS.index(clip.value) + 1) % len(CLIPS)]

    def redraw_histogram() -> None:
        # Drawing the SVG takes about 50 ms and holds the GIL, so this redraws
        # at most once a second, and only while someone shows the page.
        drawn = None
        while not stopping.wait(1.0):
            key = (timeline.state.time, trail.value)
            if key != drawn and histogram_pane.has_viewers:
                draw_histogram(histogram, signal_window(*key)[1])
                histogram_pane.update(histogram)
                drawn = key

    threading.Thread(target=redraw_histogram, daemon=True).start()


def build_scene(page: leika.Page, viser_server: viser.ViserServer) -> Callable[[float], None]:
    """A Viser point cloud and the controls that steer it, on their own page.
    Returns the function that spins the cloud with the timeline."""
    page.panes.add_viser(viser_server, pane_id="scene", title="Live Viser scene")
    gui = page.gui
    with gui.add_folder("Point cloud"):
        shape = gui.add_dropdown("Shape", CLOUD_SHAPES)
        amount = gui.add_slider("Points", 6_000, min=500, max=20_000, step=500)
        size = gui.add_slider("Point size", 0.02, min=0.005, max=0.06, step=0.005)
        color = gui.add_color("Color", (230, 180, 80))
        position = gui.add_vector(
            "Position", (0.0, 0.0, 0.0), min=(-1.0, -1.0, -1.0), max=(1.0, 1.0, 1.0), step=0.05
        )
    with gui.add_folder(None):  # Groups rows without a title or an outline.
        spin = gui.add_checkbox("Spin", False, hint="Turns the cloud with the timeline.")
        turn = gui.add_button("Hold to turn", icon=leika.Icon.ROTATE_CW)
        view = gui.add_button(tuple(VIEWS), label="View")

    cloud = None
    angle = 0.0  # Turned by hand, in radians.

    def rebuild_cloud(_: object = None) -> None:
        nonlocal cloud
        points = cloud_points(shape.value, int(amount.value))
        # Adding under the same name replaces the node.
        cloud = viser_server.scene.add_point_cloud(
            "/cloud",
            points=points,
            colors=np.tile(np.asarray(color.value, dtype=np.uint8), (len(points), 1)),
            point_size=float(size.value),
            position=position.value,
        )

    for control in (shape, amount, size, color):
        control.on_update(rebuild_cloud)
    rebuild_cloud()

    @position.on_update
    def _(_) -> None:
        if cloud is not None:
            cloud.position = position.value

    def pose(now: float) -> None:
        if cloud is not None:
            half = 0.5 * (angle + (RATE * now if spin.value else 0.0))
            cloud.wxyz = (float(np.cos(half)), 0.0, 0.0, float(np.sin(half)))

    @turn.on_hold(callback_hz=30.0)
    def _(_) -> None:
        nonlocal angle
        angle += 0.05
        pose(0.0)

    @view.on_click
    def _(event: leika.GuiEvent[Any]) -> None:
        for client in viser_server.get_clients().values():
            client.camera.position, client.camera.look_at = (
                VIEWS[event.target.value],
                (0.0, 0.0, 0.0),
            )

    def spin_with(now: float) -> None:
        if spin.value:
            pose(now)

    return spin_with


def build_stress(page: leika.Page, stopping: threading.Event) -> None:
    """Worst-case data for a viewer to poke at, one case per line or two."""
    gui, panes = page.gui, page.panes

    # Many panes, titled and shaped as real data can be.
    grid = panes.add_grid(columns=5)
    shapes = [
        (LONG_TITLE, ramp(200, 4000)),  # A panorama under a long title.
        ("J", ramp(2400, 120)),  # A tall strip under one letter.
        ("", ramp(1, 1)),  # One pixel, untitled.
        (SCRIPTS["Arabic"], ramp(240, 320, 4)),  # Translucent, under right-to-left text.
        (LONG_PATH, ramp(240, 320)),
        (SCRIPTS["Emoji"], ramp(240, 320)),
        (SCRIPTS["Chinese"], ramp(240, 320)),
        (SCRIPTS["German"], ramp(240, 320)),
        *((f"Camera {index}", ramp(240, 320)) for index in range(9, 25)),
    ]
    for index, (title, image) in enumerate(shapes):
        grid.add_image(image, pane_id=f"stress-{index}", title=title)
    grid.add_pane(
        pane_id="stress-loading", loading=f"Rendering frame 1,284 of 10,000 for {LONG_NAME}…"
    )
    rng = np.random.default_rng(0)
    grid.add_plotly(
        go.Figure(
            go.Scattergl(x=rng.normal(size=200_000), y=rng.normal(size=200_000), mode="markers")
        ),
        pane_id="stress-points",
        title="200,000 points",
    )

    with gui.add_folder("Text"):
        gui.add_text(LONG_TITLE, f"{LONG_NAME}, {LONG_TITLE}")  # Long label and value.
        gui.add_text("Path", LONG_PATH)  # Unbroken strings.
        gui.add_text("Link", LONG_URL)
        gui.add_text("Email", LONG_EMAIL)
        for script, text in SCRIPTS.items():  # Non-Latin, right-to-left and emoji text.
            gui.add_text(script, text)
        gui.add_text(SCRIPTS["Arabic"], SCRIPTS["Hebrew"], editable=False)
        gui.add_text("J", "")  # One letter, and nothing.
        gui.add_text("Blank", "   ")
        gui.add_text("Escaped", "<script>alert(1)</script> &amp; **bold**")
        gui.add_text("Two lines", "Line one\nLine two")
        gui.add_checkbox(LONG_TITLE, True)
        gui.add_button(LONG_FILENAME)
        gui.add_button(("A", LONG_FILENAME, SCRIPTS["Arabic"]), label="Choose")
        gui.add_toggle(tuple(f"Option {n}" for n in range(1, 13)), label="Twelve", multiple=True)
        gui.add_dropdown("Owner", (LONG_NAME, *SCRIPTS.values(), LONG_PATH, "J"))

    with gui.add_folder("Numbers"):
        gui.add_number("Seed", 2**53 - 1)  # The largest whole number a browser holds exactly.
        gui.add_number("Parameters", 175_000_000_000)
        gui.add_number("Learning rate", 3e-7)
        gui.add_number("Balance", -12_345_678.901234)
        gui.add_number("Sum", 0.1 + 0.2)
        gui.add_slider(
            "Delay (ns)", 0, min=-1_000_000_000, max=1_000_000_000, step=1, show_value=True
        )
        gui.add_slider("Tolerance", 1e-6, min=1e-9, max=1e-3, step=1e-9, show_value=True)
        gui.add_multi_slider(
            "Eight thumbs",
            (0, 10, 20, 30, 40, 50, 60, 100),
            min=0,
            max=100,
            step=1,
            fixed_endpoints=True,
            marks=(0, 25, (50, "half"), 75, 100),
        )
        gui.add_vector("Position (m)", (1e9, -1e-9, 123_456.789))
        gui.add_progress_bar(100.0)

    with gui.add_folder("Collections"):
        gui.add_dropdown("Episode", [f"episode_{index:05d}" for index in range(10_000)])
        gui.add_list("Queue", [f"sweep/run-{index:04d}" for index in range(500)])
        gui.add_list("Checks", [(f"Check {i}", i % 3 == 0) for i in range(300)], mark="check")
        gui.add_list("Empty", ())
        gui.add_list("One", ("Only entry",), mark="radio")
        with ExitStack() as nesting:
            for depth in range(1, 9):
                nesting.enter_context(gui.add_folder(f"Level {depth}"))
            gui.add_checkbox("Eight folders deep", True)

    with gui.add_folder("Long Markdown"):
        report = sweep_report(40)
        gui.add_text(None, report, editable=False, markdown=True)
        gui.add_preview_button("Read the report", report.encode(), filename="report.md")
        gui.add_preview_button("Read it as plain text", report.encode(), filename="report.txt")
        gui.add_preview_button(
            "Preview past its size limit", report.encode(), filename="report.md", max_bytes=1_000
        )

    with gui.add_folder("Load"):
        fast = gui.add_checkbox("Update at 60 Hz", False)
        clock = gui.add_playback("Python clock", duration=10.0, playing=True)
        frames = gui.add_number("Frames", 0)
        level = gui.add_progress_bar(0.0)
        burst = gui.add_button("Fire 50 notifications")
        slow = gui.add_button("Run a 5 s callback")
        long_modal = gui.add_button("Open a long modal")
        more = gui.add_button(("Add 10 panes", "Remove them"), label="Panes")
    for index in range(1, 31):
        gui.add_command(f"Stress command {index}: {LONG_TITLE}", description=LONG_PATH)

    def update_fast() -> None:
        while not stopping.wait(1 / 60):
            if fast.value:
                clock.advance(1 / 60)
                frames.value += 1
                level.value = frames.value % 101

    threading.Thread(target=update_fast, daemon=True).start()

    @burst.on_click
    def _(_) -> None:
        for index in range(1, 51):
            body = LONG_PATH if index % 2 else SCRIPTS["Arabic"]
            gui.add_notification(f"Notification {index} of 50", body, auto_close_seconds=8.0)

    @slow.on_click
    def _(_) -> None:
        note = gui.add_notification(
            "Working", "5 s left", loading=True, with_close_button=False, auto_close_seconds=None
        )
        for left in range(4, -1, -1):
            time.sleep(1.0)
            note.body = f"{left} s left"
        note.update(
            title="Done",
            body="The callback took 5 s.",
            loading=False,
            with_close_button=True,
            auto_close_seconds=3.0,
        )

    @long_modal.on_click
    def _(_) -> None:
        with gui.add_modal(f"{LONG_FILENAME} {LONG_PATH}") as modal:
            gui.add_text(None, sweep_report(10), editable=False, markdown=True)
            gui.add_list("Queue", [f"sweep/run-{index:04d}" for index in range(100)])
            gui.add_button("Close").on_click(lambda _: modal.close())

    added: list[leika.PaneHandle] = []

    @more.on_click
    def _(event: leika.GuiEvent[Any]) -> None:
        if event.target.value == "Remove them":
            while added:
                added.pop().remove()
            return
        column = panes.add_column()  # Stacked under the latest pane.
        for _ in range(10):
            added.append(column.add_image(ramp(120, 160), title=f"Added {len(added) + 1}"))


def build(
    server: leika.Server, viser_server: viser.ViserServer, stopping: threading.Event
) -> Callable[[int, float], None]:
    """Fill every page, and return the function the main loop calls each frame
    with the frame's number and the seconds since the last one."""
    timeline, trail, render = build_signals(server)
    build_workspace(server)
    build_analysis(
        server.pages.add("Analysis", page_id="analysis"), viser_server, timeline, trail, stopping
    )
    spin_with = build_scene(server.pages.add("3D scene", page_id="scene"), viser_server)
    build_stress(server.pages.add("Stress", page_id="stress"), stopping)

    def tick(frame: int, elapsed: float) -> None:
        now = timeline.advance(elapsed).time
        spin_with(now)
        render(frame, now)

    return tick


def main() -> None:
    stopping = threading.Event()
    # Released Viser does not report the port it picks for port=0, so start at
    # a concrete one; Viser probes upward when it is taken.
    viser_server = viser.ViserServer(host="127.0.0.1", port=8081, verbose=False)
    try:
        with leika.Server(workspace_id="all-features", label="Live signals") as server:
            tick = build(server, viser_server, stopping)
            print(f"Open {server.url}")
            previous = time.monotonic()
            for frame in count():
                now = time.monotonic()
                tick(frame, now - previous)
                previous = now
                time.sleep(max(0.0, 1 / 30 - (time.monotonic() - now)))
    except KeyboardInterrupt:
        pass
    finally:
        stopping.set()
        viser_server.stop()


if __name__ == "__main__":
    main()
