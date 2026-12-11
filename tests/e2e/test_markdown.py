from __future__ import annotations

from playwright.sync_api import expect

# Braces and `<br>` once failed the whole document, read as MDX; READMEs
# written for GitHub contain both.
GITHUB_DOC = """\
# Notes

Paths look like `runs/seed{3,6}`, and sets like {3.0, 6.0}.

| what | detail |
|---|---|
| a table cell | first line<br>second line |

[example](https://example.com)
"""


def test_a_document_written_for_github_renders_and_links_out_without_a_referrer(
    leika_server, leika_page
):
    leika_server.gui.add_text(None, GITHUB_DOC, editable=False, markdown=True, multiline=True)
    expect(leika_page.get_by_role("heading", name="Notes")).to_be_visible(timeout=15_000)
    expect(leika_page.get_by_text("runs/seed{3,6}")).to_be_visible()
    expect(leika_page.get_by_text("and sets like {3.0, 6.0}")).to_be_visible()
    expect(leika_page.get_by_role("table")).to_be_visible()
    assert leika_page.locator("td br").count() == 1
    rel = leika_page.get_by_role("link", name="example").get_attribute("rel")
    assert {"noreferrer", "noopener"} <= set((rel or "").split())
