from __future__ import annotations

from collections.abc import Generator

import pytest
from playwright.sync_api import Page

import leika
import leika._client_autobuild

from .utils import find_free_port, open_leika


@pytest.fixture()
def browser_context_args(browser_context_args: dict) -> dict:
    return {
        **browser_context_args,
        "viewport": {"width": 960, "height": 700},
        "device_scale_factor": 1,
        "reduced_motion": "reduce",
    }


@pytest.fixture(scope="session", autouse=True)
def _build_client_once() -> None:
    """Build the client once, so each server skips rehashing its sources."""
    leika._client_autobuild.ensure_client_is_built()
    leika._client_autobuild.ensure_client_is_built = lambda: None


@pytest.fixture()
def leika_server(request: pytest.FixtureRequest) -> Generator[leika.Server, None, None]:
    server = leika.Server(
        host="127.0.0.1", port=find_free_port(), workspace_id=request.node.name, verbose=False
    )
    try:
        yield server
    finally:
        server.stop()


@pytest.fixture()
def gui(leika_server: leika.Server) -> leika.GuiApi:
    return leika_server.gui


@pytest.fixture()
def page_errors() -> list[str]:
    """Uncaught errors in the test's page; any of them fails the test."""
    return []


@pytest.fixture()
def page(page: Page, page_errors: list[str]) -> Generator[Page, None, None]:
    page.on("pageerror", lambda error: page_errors.append(str(error)))
    yield page
    assert page_errors == []


@pytest.fixture()
def leika_page(leika_server: leika.Server, page: Page) -> Page:
    # The server is set up first, so the page's error check runs before it stops.
    return open_leika(page, leika_server.url)
