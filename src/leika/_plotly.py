"""Plotly serialization shared by GUI plots and Plotly panes; Plotly is an
optional dependency, imported only when a figure is used."""

from __future__ import annotations

import functools
import json
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import plotly.graph_objects as go


def plotly_config(config: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Return a private JSON copy of a Plotly config mapping."""
    if config is None:
        return None
    if not isinstance(config, Mapping):
        raise TypeError("Plotly config must be a mapping or None.")
    return json.loads(json.dumps(dict(config)))


def plotly_json(figure: go.Figure, config: dict[str, Any] | None) -> str:
    """Serialize a figure, with its config, for the browser. A figure without a
    template, or with Plotly's stock default, is sent without one, and takes the
    browser's light or dark template."""
    import plotly.graph_objects as go

    if not isinstance(figure, go.Figure):
        raise TypeError("figure must be a plotly.graph_objects.Figure.")
    plot = figure.to_dict()
    layout = plot.setdefault("layout", {})
    if layout.get("template") in (None, _stock_template()):
        layout.pop("template", None)
    if config is not None:
        plot["config"] = config
    return _json(plot)


def plotly_figure(source: str) -> go.Figure:
    """Rebuild an independent figure from :func:`plotly_json` output."""
    import plotly.graph_objects as go

    plot = json.loads(source)
    plot.pop("config", None)
    layout = plot.setdefault("layout", {})
    themed = "template" not in layout
    if themed:
        # An empty template keeps Plotly from applying its global default.
        layout["template"] = {}
    figure = go.Figure(plot)
    if themed:
        figure.layout.template = None
    return figure


@functools.cache
def plotly_theme_templates() -> str:
    """Light and dark templates for figures that leave theming to the viewer:
    Plotly's white and dark ones, transparent so a figure sits on whatever shows
    it, with compact margins for each side a figure leaves unset, and mode bar
    colors set outright since Plotly derives them from the paper. A pane
    deepens the top margin in the browser, below its title row and mode bar."""
    import plotly.io as pio

    def themed(name: str, ink: str) -> dict[str, Any]:
        template = pio.templates[name].to_plotly_json()
        template["layout"].update(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            # Plotly's 80/80/100/80 default leaves a small plot little room;
            # the axes' automargin grows a side for labels that need more.
            margin={"l": 48, "r": 16, "t": 40, "b": 40},
            modebar={
                "bgcolor": "rgba(0,0,0,0)",
                "color": f"rgba({ink},0.35)",
                "activecolor": f"rgba({ink},0.75)",
            },
        )
        return template

    templates = {
        "light": themed("plotly_white", "0,0,0"),
        "dark": themed("plotly_dark", "255,255,255"),
    }
    return _json(templates)


def _json(value: Any) -> str:
    """Compact JSON as Plotly's encoder writes it, with non-finite numbers as
    null. That encoder parses and writes its output again whenever the text
    holds "NaN" or "Infinity", which a large base64 array does by chance;
    writing strictly first leaves that to a real non-finite number."""
    from plotly.utils import PlotlyJSONEncoder

    encoder = PlotlyJSONEncoder(separators=(",", ":"))
    try:
        return json.dumps(value, default=encoder.default, allow_nan=False, separators=(",", ":"))
    except ValueError:
        return encoder.encode(value)


@functools.cache
def _stock_template() -> dict[str, Any]:
    import plotly.io as pio

    return pio.templates["plotly"].to_plotly_json()
