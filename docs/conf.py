"""Sphinx configuration; ``make docs`` builds into ``docs/_build/html``."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from leika import __version__  # noqa: E402

project = "Leika"
author = "Will Liang"
copyright = "2026 Leika"  # noqa: A001
release = version = __version__

extensions = [
    "myst_parser",
    "sphinx.ext.autodoc",
    "sphinx.ext.autosummary",
    "sphinx.ext.intersphinx",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
    "sphinx_copybutton",
]

templates_path = ["_templates"]
exclude_patterns = ["_build", ".DS_Store"]
source_suffix = {".rst": "restructuredtext", ".md": "markdown"}

myst_enable_extensions = ["colon_fence", "deflist", "fieldlist"]
myst_heading_anchors = 3
# The README's H1 is raw HTML, the centered lockup GitHub and PyPI can show,
# so MyST sees the page start at an H2 and warns.
suppress_warnings = ["myst.header"]

autosummary_generate = True
autodoc_member_order = "bysource"
autodoc_typehints = "description"
autodoc_typehints_description_target = "documented_params"
autodoc_default_options = {"members": True, "show-inheritance": True}
# Plotly is optional, and the docs build installs only the docs extra.
autodoc_mock_imports = ["plotly"]

napoleon_google_docstring = True
napoleon_numpy_docstring = False

nitpicky = True
# Private implementation types that autodoc shows in public signatures.
nitpick_ignore_regex = [
    ("py:class", r"leika\._.*"),
    ("py:obj", r"leika\._.*"),
    ("py:class", r"_.*"),
    ("py:class", r"(?:GuiEvent\[Any\]|IntOrFloat|PaneLoading|StringType|TGuiHandle|go\.Figure)"),
]
# Real APIs that Python's inventory names differently from the annotations.
nitpick_ignore = [
    ("py:attr", "Server.gui"),
    ("py:class", "asyncio.events.AbstractEventLoop"),
]

intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "numpy": ("https://numpy.org/doc/stable", None),
}

html_theme = "furo"
html_title = "leika"  # Lowercase, like the wordmark.
html_static_path = ["_static"]
# Without one, GitHub Pages serves the user site's /favicon.ico.
html_favicon = html_logo = "_static/leika.svg"
html_css_files = ["leika.css"]
pygments_style = "a11y-light"
pygments_dark_style = "native"

# The client's color tokens (`src/leika/client/src/index.css`): the page is
# the window's chrome and the sidebar a card on it, as the docked control
# panel is. With them, the keyword and string colors of the two Pygments
# styles for API signatures, which sit outside `.highlight`.
_light_tokens = {
    "background": "#f8f8f8",
    "foreground": "oklch(0.145 0 0)",
    "card": "#ffffff",
    "muted": "#efefef",
    "muted-foreground": "oklch(0.55 0 0)",
    "accent": "#efefef",
    "destructive": "oklch(0.577 0.245 27.325)",
    "border": "oklch(0.922 0 0)",
    "input": "oklch(0.922 0 0)",
    "ring": "oklch(0.556 0 0)",
    "sidebar": "#ffffff",
    "sidebar-border": "oklch(0.922 0 0)",
    "code-keyword": "#8045e5",
    "code-string": "#163",
    "radius": "calc(0.375rem * var(--leika-corner-scale))",
    "radius-md": "calc(var(--radius) * 0.8)",
    "radius-xl": "calc(var(--radius) * 1.4)",
    "shadow-md": "0 4px 6px -1px rgb(0 0 0 / 0.1), 0 2px 4px -2px rgb(0 0 0 / 0.1)",
}
_dark_tokens = {
    "background": "#1c1c1d",
    "foreground": "oklch(0.985 0 0)",
    "card": "#252527",
    "muted": "#333335",
    "muted-foreground": "oklch(0.708 0 0)",
    "accent": "#333335",
    "destructive": "oklch(0.704 0.191 22.216)",
    "border": "oklch(1 0 0 / 10%)",
    "input": "oklch(1 0 0 / 15%)",
    "ring": "oklch(0.708 0 0)",
    "sidebar": "#252527",
    "sidebar-border": "oklch(1 0 0 / 10%)",
    "code-keyword": "#6ebf26",
    "code-string": "#ed9d13",
}

# Furo's variables pointed at those tokens. Furo's dark stylesheet redeclares
# every variable, so both schemes need the full set.
_furo = {
    # Geist at the client's 13px and 11px, absolute so they cannot compound.
    "font-stack": '"Geist Variable", ui-sans-serif, system-ui, -apple-system, sans-serif',
    "font-stack--monospace": (
        'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", '
        '"Courier New", monospace'
    ),
    "code-font-size": "0.8125rem",
    "api-font-size": "0.8125rem",
    "sidebar-item-font-size": "0.8125rem",
    "sidebar-search-input-font-size": "0.8125rem",
    "admonition-font-size": "0.8125rem",
    "admonition-title-font-size": "0.8125rem",
    "toc-font-size": "0.75rem",
    "sidebar-caption-font-size": "0.6875rem",
    "toc-title-font-size": "0.6875rem",
    "color-foreground-primary": "var(--foreground)",
    "color-foreground-secondary": "var(--muted-foreground)",
    "color-foreground-muted": "var(--muted-foreground)",
    "color-foreground-border": "var(--border)",
    "color-background-primary": "var(--background)",
    "color-background-secondary": "var(--muted)",
    "color-background-hover": "var(--accent)",
    "color-background-hover--transparent": "transparent",
    "color-background-border": "var(--border)",
    # Links as the client's icon buttons: muted at rest, foreground on hover.
    "color-brand-primary": "var(--foreground)",
    "color-brand-content": "var(--foreground)",
    "color-brand-visited": "var(--foreground)",
    "color-link": "var(--muted-foreground)",
    "color-link--visited": "var(--muted-foreground)",
    "color-link-underline": "currentColor",
    "color-link-underline--hover": "currentColor",
    "color-link-underline--visited": "currentColor",
    "color-link-underline--visited--hover": "currentColor",
    # These two replace the values Furo takes from the Pygments styles.
    "color-code-background": "var(--muted)",
    "color-code-foreground": "var(--foreground)",
    "color-highlighted-background": "var(--border)",
    "color-api-background": "var(--muted)",
    "color-api-background-hover": "var(--muted)",
    "color-api-name": "var(--foreground)",
    "color-api-pre-name": "var(--muted-foreground)",
    "color-api-keyword": "var(--muted-foreground)",
    "color-admonition-background": "var(--card)",
    "color-admonition-title": "var(--foreground)",
    "color-admonition-title-background": "transparent",
    "color-table-header-background": "transparent",
    "color-sidebar-background": "var(--sidebar)",
    "color-sidebar-background-border": "var(--sidebar-border)",
    "color-sidebar-link-text--top-level": "var(--muted-foreground)",
    "color-sidebar-item-background--current": "var(--accent)",
    "color-sidebar-item-background--hover": "var(--accent)",
    "color-sidebar-item-expander-background--hover": "var(--accent)",
    "color-sidebar-search-background": "transparent",
    "color-sidebar-search-background--focus": "transparent",
    "color-sidebar-search-border": "var(--input)",
}
# Admonitions as shadcn alerts without title bars; only warnings keep a color.
for _kind in ("note", "hint", "tip", "important", "seealso", "admonition-todo"):
    _furo[f"color-admonition-title--{_kind}"] = "var(--foreground)"
    _furo[f"color-admonition-title-background--{_kind}"] = "transparent"
for _kind in ("warning", "caution", "danger", "attention", "error"):
    _furo[f"color-admonition-title--{_kind}"] = "var(--destructive)"
    _furo[f"color-admonition-title-background--{_kind}"] = "transparent"

html_theme_options = {
    "light_css_variables": {**_light_tokens, **_furo},
    "dark_css_variables": {**_dark_tokens, **_furo},
    "top_of_page_buttons": [],
}


def _drop_icon_attribute_list(app, what, name, obj, options, lines):
    """Drop ``leika.Icon``'s list of every Lucide icon, about 2,000 entries.

    ``docs/api/icons.rst`` points at lucide.dev instead.
    """
    if name != "leika.Icon":
        return
    for index, line in enumerate(lines):
        if line.strip() == "Attributes:":
            del lines[index:]
            break


def setup(app):
    # Ahead of napoleon (priority 500), which would expand the block first.
    app.connect("autodoc-process-docstring", _drop_icon_attribute_list, priority=400)
