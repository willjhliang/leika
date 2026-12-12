Panes
=====

.. currentmodule:: leika

Panes are the workspace's content surfaces. Python owns their existence,
content, visibility and first placement; the browser owns their arrangement.
See :doc:`../panes` for a guide.

Pane API
--------

.. autoclass:: Panes
   :members:
   :inherited-members:

.. autoclass:: PaneOptions
   :members:

Handles
-------

.. autoclass:: PaneHandle
   :members:

.. autoclass:: ImagePaneHandle
   :members:
   :inherited-members:

.. autoclass:: MatplotlibPaneHandle
   :members:
   :inherited-members:

.. autoclass:: PlotlyPaneHandle
   :members:
   :inherited-members:

.. autoclass:: VideoPaneHandle
   :members:
   :inherited-members:

.. autoclass:: ViserPaneHandle
   :members:
   :inherited-members:

Layout
------

.. autoclass:: PaneGroup
   :members:
   :inherited-members:

.. autoclass:: PaneGrid
   :members:
   :inherited-members:

Types
-----

.. autodata:: PaneId

.. autodata:: ContentFit

.. autodata:: PaneLoading
