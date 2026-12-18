---
title: API reference
nav: Overview
description: Every public name in leika, generated from its docstrings, grouped by the server, pages, panes, the GUI and icons.
---

Every name documented here is importable from `leika`; modules with a leading
underscore are private. Start with the [Server](server.md), then use
[Pages](pages.md) to divide the workspace and [Panes](panes.md) to fill each
page; the [GUI](gui.md) reference covers each page's control panel.

Every object raises `AttributeError` when assigned an attribute it doesn't
have or one that is read-only, so a misspelled setting fails where it is made.
