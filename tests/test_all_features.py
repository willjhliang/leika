from __future__ import annotations

import socket
import threading

import pytest

pytest.importorskip("matplotlib")
pytest.importorskip("plotly")
# The example draws with Viser 1.1's scene API, newer than the 0.2.11 floor.
viser = pytest.importorskip("viser", minversion="1.1")
all_features = pytest.importorskip("examples.all_features")

import leika  # noqa: E402


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_all_features_builds_every_page_and_renders_frames() -> None:
    stopping = threading.Event()
    viser_server = viser.ViserServer(host="127.0.0.1", port=free_port(), verbose=False)
    try:
        with leika.Server(host="127.0.0.1", port=0, label="Live signals", verbose=False) as server:
            tick = all_features.build(server, viser_server, stopping)
            assert [page.name for page in server.pages] == [
                "Live signals",
                "Analysis",
                "3D scene",
                "Stress",
            ]
            for frame in range(4):
                tick(frame, 1 / 30)
    finally:
        stopping.set()
        viser_server.stop()
