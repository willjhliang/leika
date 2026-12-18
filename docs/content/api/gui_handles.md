---
title: GUI handles
description: The handles that GuiApi's add_* methods return, by kind, with their events and commands.
---

Handles are returned by the `leika.GuiApi.add_*` methods. Input handles carry
a `value` and support `on_update` callbacks; container handles can be used
as context managers to scope the controls added inside them.

Assigning a property or calling `update(...)` publishes the change in one
message. Removal is terminal and removes every descendant; removing twice
warns. Commands, modals and notifications follow the same lifecycle.

## Dynamic dropdowns

Both plain and searchable dropdowns support `on_open`. Use it to rescan a
changing source when the menu opens, with `on_update` to apply a selection:

```python
checkpoint = server.gui.add_dropdown("Checkpoint", ("Choose a checkpoint",))


@checkpoint.on_open
def refresh(event):
    checkpoint.options = tuple(p.name for p in run_dir.glob("*.pt")) or ("Choose a checkpoint",)


@checkpoint.on_update
def select(event):
    if event.client is not None and event.value != "Choose a checkpoint":
        load_checkpoint(run_dir / event.value)
```

When new options drop the selected value, the first option is selected and
`on_update` fires with `event.client` set to `None`.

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

::: leika.GuiUploadButtonHandle exclude=value

::: leika.UploadedFile

::: leika.GuiDownloadButtonHandle

::: leika.GuiPreviewButtonHandle

## Colors and vectors

::: leika.GuiColorHandle

::: leika.GuiVectorHandle

## Containers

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

## Events and commands

::: leika.GuiEvent

::: leika.CommandHandle

::: leika.CommandEvent

## Types

::: leika.FileContent
