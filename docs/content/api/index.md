---
title: API reference
nav: Overview
description: Every public name in leika, generated from its docstrings, grouped by the server, pages, panes, the GUI and icons.
---

Every name documented here is importable directly from `leika`. Modules with
a leading underscore are implementation detail and are not part of the public
surface.

Start with the [Server](server.md) lifecycle, then use [Pages](pages.md) to
partition the workspace and [Panes](panes.md) to populate each page. The GUI
reference covers the controls in each page's control panel.

Every object raises `AttributeError` when assigned an attribute it doesn't
have or one that is read-only, so a misspelled setting fails where it is made.
