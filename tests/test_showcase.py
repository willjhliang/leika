from __future__ import annotations

import pytest

# The showcase draws with Viser 1.1's scene API, newer than the 0.2.11 floor.
viser = pytest.importorskip("viser", minversion="1.1")
showcase = pytest.importorskip("examples.showcase")

import leika  # noqa: E402


def test_showcase_builds_its_page_and_poses_and_styles_the_episode() -> None:
    viser_server = viser.ViserServer(host="127.0.0.1", port=8081, verbose=False)
    try:
        with leika.Server(host="127.0.0.1", port=0, label="Allegro Cube", verbose=False) as server:
            showcase.build(server, viser_server)
            assert [page.name for page in server.pages] == ["Allegro Cube"]
        episode = showcase.Episode.load()
        scene = showcase.HandScene(viser_server, episode)
        for frame in (0, episode.frames // 2, episode.frames - 1):
            scene.show(frame, goal=True)
        scene.style("Wireframe", 0.5, (255, 0, 0))
        assert scene.links["thumb_link_3"].color == (255, 0, 0)
        assert scene.links["palm_link"].color != (255, 0, 0)
        assert all(handle.wireframe and handle.opacity == 0.5 for handle in scene.links.values())
    finally:
        viser_server.stop()
