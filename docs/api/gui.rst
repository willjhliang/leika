GUI
===

.. currentmodule:: leika

``Server.gui`` builds the default page's control panel, and each page's
:attr:`Page.gui` builds that page's. Each ``add_*`` method returns a handle
whose ``value`` reflects the browser's current state.

Labels and options that do not fit end in an ellipsis and show in full on
hover. An open dropdown widens to fit its longest option, up to 32rem or the
window width. Button groups, toggles and tabs wrap onto more rows.

Dropdowns and popovers close on a click outside them, including over an
embedded Viser scene, and consume that click.

.. autoclass:: GuiApi
   :members:

.. autoclass:: GuiOptions
   :members:

.. autoclass:: GuiInputOptions
   :members:

.. autoclass:: GuiButtonOptions
   :members:

.. autoclass:: GuiContainer
   :members:

.. autoclass:: GuiVideoControlsHandle
   :members:

.. autoclass:: VideoTimelineEvent
   :members:

.. autoclass:: GuiPlaybackHandle
   :members:
   :inherited-members: update, remove

.. autoclass:: PlaybackState
   :members:

.. autoclass:: PlaybackEvent
   :members:
