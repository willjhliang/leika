---
title: GUI
description: GuiApi, which builds a page's control panel, with its options, containers and playback handles.
---

`Server.gui` builds the default page's control panel, and each page's
[`Page.gui`](leika.Page.gui) builds that page's. Each `add_*` method returns a
handle whose `value` reflects the browser's current state.

Labels and options that do not fit end in an ellipsis and show in full on
hover. An open dropdown widens to fit its longest option, up to 32rem or the
window width. Button groups and toggles wrap onto more rows.

Dropdowns and popovers close on a click outside them, including over an
embedded Viser scene, and consume that click.

::: leika.GuiApi

::: leika.GuiOptions

::: leika.GuiInputOptions

::: leika.GuiButtonOptions

::: leika.GuiContainer

::: leika.GuiVideoControlsHandle

::: leika.VideoTimelineEvent

::: leika.GuiPlaybackHandle inherited

::: leika.PlaybackState

::: leika.PlaybackEvent
