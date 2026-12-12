"""A dropdown draws at most 100 options, since each one costs the open popup
time: a longer list opens searchable, showing its first matches."""

from __future__ import annotations

from playwright.sync_api import expect

from .utils import find_gui_row, wait_until


def test_a_long_dropdown_opens_searchable_with_its_first_matches(gui, leika_page):
    page = leika_page
    dropdown = gui.add_dropdown("Episode", tuple(f"episode_{index:05d}" for index in range(10_000)))
    gui.add_dropdown("Run", tuple(f"run_{index}" for index in range(100)))

    # A hundred options keep the plain list, every one drawn.
    find_gui_row(page, "Run").get_by_role("combobox").click()
    plain = page.locator('[data-slot="select-content"][data-open]')
    expect(plain.get_by_role("option")).to_have_count(100)
    page.keyboard.press("Escape")
    expect(plain).to_have_count(0)

    find_gui_row(page, "Episode").get_by_role("combobox").click()
    popup = page.locator('[data-slot="combobox-content"][data-open]')
    expect(popup.get_by_role("option")).to_have_count(100)
    # Only the selected option keeps room for its check, as in the plain list.
    expect(popup.get_by_role("option").first).to_have_css("padding-right", "32px")
    expect(popup.get_by_role("option").nth(1)).to_have_css("padding-right", "6px")
    note = popup.locator('[data-slot="combobox-limit-note"]')
    expect(note).to_have_text("Showing the first 100 matches. Type to narrow the list.")
    popup.get_by_role("combobox", name="Search options").fill("episode_0995")
    expect(popup.get_by_role("option")).to_have_count(10)
    expect(note).to_have_count(0)
    popup.get_by_role("option", name="episode_09951", exact=True).click()
    wait_until(lambda: dropdown.value == "episode_09951")
