---
title: GUI
description: GuiApi, which adds controls to a page's control panel, the handles it returns by kind, and their events and types.
---

Each page's [`Page.gui`](leika.Page.gui), and `Server.gui` for the default
page, is a [`GuiApi`](leika.GuiApi): its `add_*` methods add controls to the
control panel and return their handles.

Every handle has an `id`. Assigning a property, or calling `update(...)` for
several, publishes the change in one message. `remove()` is terminal: it
removes the handle and everything inside it, later updates and callback
registrations raise `RuntimeError`, reads return the last state, and removing
again warns. Callbacks registered with any `on_*` method run in a thread pool;
async ones run on the server's event loop, which avoids races between them.

Labels and options that do not fit end in an ellipsis and scroll to their end
on hover. An open dropdown widens to fit its longest option, up to 32rem or
the window width. Button groups and toggles wrap onto more rows. Dropdowns and
popovers close on a click outside them, including over an embedded Viser
scene, and consume that click.

## GUI API

::: leika.GuiApi

::: leika.GuiOptions

::: leika.GuiInputOptions

::: leika.GuiButtonOptions

## Inputs

::: leika.GuiInputHandle

::: leika.GuiCheckboxHandle

::: leika.GuiTextHandle

::: leika.GuiListHandle

::: leika.GuiNumberHandle

::: leika.GuiSliderHandle

::: leika.GuiMultiSliderHandle

::: leika.GuiDropdownHandle

::: leika.GuiButtonHandle

::: leika.GuiButtonGroupHandle

::: leika.GuiToggleGroupHandle

::: leika.GuiUploadButtonHandle

::: leika.GuiDownloadButtonHandle

::: leika.GuiPreviewButtonHandle

## Colors and vectors

::: leika.GuiColorHandle

::: leika.GuiVectorHandle

## Containers

::: leika.GuiContainer

::: leika.GuiFolderHandle

::: leika.GuiFormHandle

::: leika.GuiModalHandle

## Display

::: leika.GuiHtmlHandle

::: leika.GuiImageHandle

::: leika.GuiPlotlyHandle

::: leika.GuiProgressBarHandle

::: leika.GuiDividerHandle

::: leika.NotificationHandle

## Playback

::: leika.GuiPlaybackHandle inherited

::: leika.PlaybackEvent

## Commands

::: leika.CommandHandle

## Events and types

::: leika.GuiEvent

::: leika.CommandEvent

::: leika.UploadedFile

::: leika.FileContent
